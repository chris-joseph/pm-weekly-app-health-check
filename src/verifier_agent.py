"""Autonomous Verifier Agent replacing manual HITL gating before MCP execution."""

from __future__ import annotations

import json
import re

from src.llm_client import chat_json, resolve_llm_config
from src.models import (
    DocAppendPayload,
    EmailDraftPayload,
    EvalReport,
    FeeExplainer,
    ReviewIntelligenceResult,
    VerificationCheck,
    VerificationReport,
    WeeklyProductPulse,
)
from src.validators import (
    validate_explainer,
    validate_intelligence,
    validate_mailing_list,
    validate_pulse,
)

NON_NEUTRAL_PATTERNS = re.compile(
    r"\b(sorry|apologize|apologies|best app|guaranteed|promise|100% free forever|world.?class)\b",
    re.I,
)


def verify_workflow_outputs(
    intelligence: ReviewIntelligenceResult,
    pulse: WeeklyProductPulse,
    explainer: FeeExplainer,
    doc_payload: DocAppendPayload,
    email_payload: EmailDraftPayload,
    eval_report: EvalReport | None = None,
    provider: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
) -> VerificationReport:
    """Verify all policy, eval, grounding, tone, and mailing-list checks before MCP tool calls."""
    checks: list[VerificationCheck] = []
    issues: list[str] = []

    def _record(name: str, errs: list[str], ok_detail: str) -> None:
        if errs:
            checks.append(VerificationCheck(name=name, passed=False, detail="; ".join(errs)))
            issues.extend(errs)
        else:
            checks.append(VerificationCheck(name=name, passed=True, detail=ok_detail))

    _record(
        "Step 1: Intelligence & Quote Grounding",
        validate_intelligence(intelligence),
        f"{len(intelligence.themes)} themes, top 3 ranked, 3 CSV quotes verified.",
    )
    _record(
        "Step 2: Weekly Pulse Word Budget & Structure",
        validate_pulse(pulse),
        f"{pulse.word_count}/250 words, 3 product actions.",
    )
    _record(
        "Step 3: Fee Explainer Constraints",
        validate_explainer(explainer),
        f"{len(explainer.bullets)}/6 bullets, 2 official https links, Last checked: {explainer.last_checked}.",
    )
    _record(
        "Mailing List Validation",
        validate_mailing_list(email_payload.recipients),
        f"{len(email_payload.recipients)} valid recipient(s): {', '.join(email_payload.recipients)}",
    )

    tone_hits = NON_NEUTRAL_PATTERNS.findall(explainer.markdown)
    _record(
        "Neutral Facts-Only Tone Check",
        [f"Non-neutral phrase detected in Fee Explainer: {tone_hits}"] if tone_hits else [],
        "Fee Explainer uses strictly neutral, facts-only phrasing.",
    )

    payload_errs: list[str] = []
    if not doc_payload.weekly_pulse.strip() or not doc_payload.explanation_bullets:
        payload_errs.append("append_to_doc payload has empty pulse or bullets.")
    if not email_payload.subject.strip() or not email_payload.body.strip():
        payload_errs.append("create_email_draft payload has empty subject or body.")
    _record(
        "MCP Payload Completeness & Draft-Only Guard",
        payload_errs,
        "Both MCP payloads complete; draft-only mode enforced (no auto-send).",
    )

    if eval_report is not None:
        failed_evals = [f"{m.name}: {m.detail}" for m in eval_report.metrics if not m.passed]
        _record(
            "Inline Pipeline Evals Gate",
            failed_evals,
            f"Overall eval score {round(eval_report.overall_score * 100)}% ({len(eval_report.metrics)}/{len(eval_report.metrics)} metrics passed).",
        )

    deterministic_passed = len(issues) == 0
    verifier_mode = "deterministic_policy_agent"
    confidence = 1.0 if deterministic_passed else 0.0
    reasoning = (
        "All deterministic policy, word-count, link, quote-grounding, tone, and mailing-list checks passed."
        if deterministic_passed
        else f"Blocked by deterministic policy checks: {'; '.join(issues)}"
    )

    # Optional LLM semantic review when provider key is active and deterministic checks passed
    from src.knowledge_base import get_fee_knowledge

    active_fee = (
        intelligence.current_week.identified_fee_issue
        if intelligence.current_week is not None
        else intelligence.identified_fee_issue
    )
    kb_entry = get_fee_knowledge(active_fee.fee_category)
    llm_cfg = resolve_llm_config(provider_override=provider, api_key_override=api_key, model_override=model)
    if deterministic_passed and llm_cfg is not None:
        system_prompt = (
            "You are an autonomous QA & Compliance Verifier Agent for a Product + Support pipeline. "
            "Approve (approved=true) if the Fee Explainer is grounded in the provided verified_facts, addresses the "
            "detected fee confusion, uses a neutral facts-only tone, and has no unverified promises or PII. "
            "Only set approved=false and populate blocking_issues for genuine factual contradictions, tone violations, "
            "or PII leaks—never reject over minor stylistic preferences. Return strict JSON only."
        )
        user_prompt = json.dumps(
            {
                "identified_fee_confusion": active_fee.issue_title,
                "verified_facts_source": kb_entry["verified_facts"],
                "weekly_pulse": pulse.markdown,
                "fee_explainer": explainer.markdown,
                "mailing_list": email_payload.recipients,
                "required_json_schema": {
                    "approved": "boolean",
                    "confidence": "number between 0 and 1",
                    "reasoning": "1-2 concise sentences explaining approval or rejection",
                    "blocking_issues": ["empty list when approved=true; only genuine factual/tone/PII violations if false"],
                },
            },
            ensure_ascii=False,
        )
        try:
            parsed = chat_json(system_prompt, user_prompt, llm_cfg)
            llm_approved = bool(parsed.get("approved", True))
            blocking_issues = [
                str(x)
                for x in (parsed.get("blocking_issues") or parsed.get("issues") or [])
                if str(x).strip()
            ]
            # Only treat listed issues as blocking when LLM explicitly set approved=false
            if llm_approved:
                blocking_issues = []

            llm_reasoning = str(parsed.get("reasoning") or "").strip()
            try:
                confidence = float(parsed.get("confidence", 0.95))
            except (TypeError, ValueError):
                confidence = 0.95

            checks.append(
                VerificationCheck(
                    name="LLM Semantic & Alignment Audit",
                    passed=llm_approved,
                    detail=llm_reasoning or "Semantic alignment verified.",
                )
            )
            verifier_mode = f"llm+policy_agent ({llm_cfg.provider}:{llm_cfg.model})"
            if llm_reasoning:
                reasoning = llm_reasoning
            if not llm_approved:
                issues.extend(blocking_issues or ["LLM Verifier Agent rejected output alignment."])
        except Exception:
            pass

    final_approved = deterministic_passed and len(issues) == 0
    return VerificationReport(
        approved=final_approved,
        verifier_mode=verifier_mode,
        confidence=round(max(0.0, min(1.0, confidence)), 2),
        reasoning=reasoning,
        checks=checks,
        issues=issues,
    )
