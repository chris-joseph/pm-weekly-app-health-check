"""Step 2 (Weekly Product Pulse <=250w) and Step 3 (Fee Explainer <=6 bullets) generators."""

from __future__ import annotations

import json
from datetime import date

from src.knowledge_base import retrieve_fee_knowledge
from src.llm_client import chat_json, resolve_llm_config
from src.models import (
    DocAppendPayload,
    EmailDraftPayload,
    FeeExplainer,
    ReviewIntelligenceResult,
    UserQuote,
    WeeklyProductPulse,
)
from src.validators import count_words


def _clip_quote(text: str, max_words: int = 18) -> str:
    """Shorten a long verbatim review excerpt cleanly for the 250-word pulse budget."""
    words = text.split()
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words]).rstrip(".,;:") + "..."


def _render_pulse_markdown(
    report_date: str,
    intelligence: ReviewIntelligenceResult,
    observation: str,
    action_ideas: list[str],
    quote_word_cap: int = 18,
) -> str:
    """Render deterministic <=250-word Weekly Product Pulse markdown."""
    theme_lines = [
        f"- **{t.name}**: {t.review_count} ({t.share_pct}%, avg {t.avg_rating}★)"
        for t in intelligence.top_3_themes
    ]
    quote_lines = [
        f'- ({q.rating}★) "{_clip_quote(q.quote, quote_word_cap)}"'
        for q in intelligence.extracted_quotes[:3]
    ]
    action_lines = [f"{idx}. {idea}" for idx, idea in enumerate(action_ideas[:3], start=1)]

    sections = [
        f"**Weekly Product Pulse ({report_date})** | {intelligence.total_reviews} reviews ({intelligence.date_range_start} to {intelligence.date_range_end})",
        "",
        "**Top Themes**",
        *theme_lines,
        "",
        "**User Quotes**",
        *quote_lines,
        "",
        "**Key Observation**",
        observation,
        "",
        "**3 Product Actions**",
        *action_lines,
    ]
    return "\n".join(sections).strip()


def generate_weekly_pulse(
    intelligence: ReviewIntelligenceResult,
    report_date: str | None = None,
    provider: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
) -> WeeklyProductPulse:
    """Generate a <=250-word Weekly Product Pulse from Step 1 insights."""
    today = report_date or date.today().isoformat()
    fee = intelligence.identified_fee_issue
    pain_themes = [t for t in intelligence.themes if t.theme_id != "positive_ux_advocacy"]
    pain_themes.sort(key=lambda t: t.negative_count, reverse=True)
    top_pain = pain_themes[0] if pain_themes else intelligence.top_3_themes[0]
    second_pain = pain_themes[1] if len(pain_themes) > 1 else top_pain

    top_pos = next((t for t in intelligence.themes if t.theme_id == "positive_ux_advocacy"), intelligence.top_3_themes[0])
    default_observation = (
        f"{top_pos.name} leads volume ({top_pos.share_pct}%, {top_pos.avg_rating}★), while {top_pain.name} "
        f"({top_pain.negative_count} negative, {top_pain.avg_rating}★) and {fee.issue_title} "
        f"({fee.negative_mention_count}/{fee.mention_count} negative mentions) represent the primary friction this period."
    )
    kw1 = ", ".join(top_pain.top_keywords[:3]) or top_pain.name.lower()
    kw2 = ", ".join(second_pain.top_keywords[:3]) or second_pain.name.lower()
    default_actions = [
        f"Disclose {fee.issue_title.lower()} clearly before order confirmation and in ledger summaries.",
        f"Audit and resolve top {top_pain.name.lower()} friction drivers ({kw1}).",
        f"Streamline {second_pain.name.lower()} workflows and customer guidance ({kw2}).",
    ]

    observation = default_observation
    action_ideas = default_actions

    llm_cfg = resolve_llm_config(provider_override=provider, api_key_override=api_key, model_override=model)
    if llm_cfg is not None:
        system_prompt = (
            "You are a Product Manager writing an internal Weekly Product Pulse for Groww. "
            "Be crisp, analytical, and strictly factual. Output JSON only."
        )
        user_prompt = json.dumps(
            {
                "top_3_themes": [t.model_dump() for t in intelligence.top_3_themes],
                "identified_fee_issue": {
                    "title": fee.issue_title,
                    "mentions": fee.mention_count,
                    "negative": fee.negative_mention_count,
                },
                "quotes": [q.quote for q in intelligence.extracted_quotes],
                "requirements": {
                    "key_observation": "1-2 sentences (<=45 words) highlighting what is going wrong / trending.",
                    "action_ideas": "Exactly 3 concrete product team action ideas (<=18 words each).",
                },
                "json_schema": {
                    "key_observation": "string",
                    "action_ideas": ["string", "string", "string"],
                },
            },
            ensure_ascii=False,
        )
        try:
            parsed = chat_json(system_prompt, user_prompt, llm_cfg)
            if isinstance(parsed.get("key_observation"), str) and parsed["key_observation"].strip():
                observation = parsed["key_observation"].strip()
            ideas = parsed.get("action_ideas")
            if isinstance(ideas, list) and len(ideas) == 3 and all(isinstance(x, str) and x.strip() for x in ideas):
                action_ideas = [x.strip() for x in ideas]
        except Exception:
            pass

    # Enforce strict <=250 word budget
    markdown = _render_pulse_markdown(today, intelligence, observation, action_ideas, quote_word_cap=18)
    for cap in (14, 10):
        if count_words(markdown) <= 250:
            break
        markdown = _render_pulse_markdown(today, intelligence, observation, action_ideas, quote_word_cap=cap)

    if count_words(markdown) > 250:
        markdown = _render_pulse_markdown(today, intelligence, default_observation, default_actions, quote_word_cap=10)

    return WeeklyProductPulse(
        date=today,
        word_count=count_words(markdown),
        markdown=markdown,
        top_themes_summary=[f"{t.name} ({t.review_count}, {t.share_pct}%)" for t in intelligence.top_3_themes],
        supporting_quotes=intelligence.extracted_quotes,
        key_observation=observation,
        action_ideas=action_ideas,
    )


def _render_explainer_markdown(
    issue_title: str,
    bullets: list[str],
    source_links: list[str],
    last_checked: str,
) -> str:
    """Render neutral, facts-only Fee Explainer markdown."""
    bullet_lines = [f"- {b}" for b in bullets[:6]]
    link_lines = [f"- Official Source {idx}: {url}" for idx, url in enumerate(source_links[:2], start=1)]
    return "\n".join(
        [
            f"### Customer Fee Clarification: {issue_title}",
            "",
            *bullet_lines,
            "",
            "**Official Sources**",
            *link_lines,
            "",
            f"Last checked: {last_checked}",
        ]
    )


def generate_fee_explainer(
    intelligence: ReviewIntelligenceResult,
    report_date: str | None = None,
    provider: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
) -> FeeExplainer:
    """Generate a <=6-bullet neutral Fee Explainer grounded dynamically in official Groww docs."""
    today = report_date or date.today().isoformat()
    fee_issue = intelligence.identified_fee_issue
    retrieval_query = " ".join(
        [
            fee_issue.issue_title,
            fee_issue.summary,
            *[q.quote for q in fee_issue.supporting_quotes],
        ]
    )
    kb = retrieve_fee_knowledge(
        query=retrieval_query,
        fee_category=fee_issue.fee_category,
        top_k=6,
    )

    bullets = list(kb["verified_facts"][:6])
    source_links = list(kb["official_links"][:2])

    llm_cfg = resolve_llm_config(provider_override=provider, api_key_override=api_key, model_override=model)
    if llm_cfg is not None:
        system_prompt = (
            "You are a factual customer support knowledge author for Groww and Groww Mutual Fund. "
            "Write in a strictly neutral, facts-only tone with zero marketing spin or apologies. "
            "Use ONLY the provided verified_facts; do not introduce external numbers. Output JSON only."
        )
        user_prompt = json.dumps(
            {
                "identified_fee_confusion": fee_issue.issue_title,
                "user_confusion_summary": fee_issue.summary,
                "sample_user_confusion_quotes": [q.quote for q in fee_issue.supporting_quotes],
                "verified_facts": kb["verified_facts"],
                "instructions": "Return 5 to 6 concise, neutral, customer-ready bullet points directly addressing the user confusion.",
                "json_schema": {"bullets": ["string"]},
            },
            ensure_ascii=False,
        )
        try:
            parsed = chat_json(system_prompt, user_prompt, llm_cfg)
            llm_bullets = parsed.get("bullets")
            if isinstance(llm_bullets, list) and 1 <= len(llm_bullets) <= 6:
                cleaned = [str(b).lstrip("-• ").strip() for b in llm_bullets if str(b).strip()]
                if 1 <= len(cleaned) <= 6:
                    bullets = cleaned
        except Exception:
            pass

    markdown = _render_explainer_markdown(
        issue_title=fee_issue.issue_title,
        bullets=bullets,
        source_links=source_links,
        last_checked=today,
    )

    return FeeExplainer(
        identified_fee_issue=fee_issue.issue_title,
        bullets=bullets[:6],
        source_links=source_links[:2],
        last_checked=today,
        markdown=markdown,
    )


def build_doc_payload(
    intelligence: ReviewIntelligenceResult,
    pulse: WeeklyProductPulse,
    explainer: FeeExplainer,
) -> DocAppendPayload:
    """Build exact structured payload required for MCP append_to_doc."""
    return DocAppendPayload(
        date=pulse.date,
        top_themes=[f"{t.name} ({t.review_count} reviews, {t.share_pct}%)" for t in intelligence.top_3_themes],
        weekly_pulse=pulse.markdown,
        identified_fee_issue=intelligence.identified_fee_issue.issue_title,
        explanation_bullets=explainer.bullets,
        source_links=explainer.source_links,
    )


def build_email_draft_payload(
    pulse: WeeklyProductPulse,
    explainer: FeeExplainer,
    recipients: list[str] | None = None,
    intelligence: ReviewIntelligenceResult | None = None,
) -> EmailDraftPayload:
    """Build Recipients, Subject, and Body for MCP create_email_draft (no auto-send)."""
    target_recipients = recipients or [
        "product-team@groww-pulse.local",
        "support-ops@groww-pulse.local",
    ]
    subject = f"Weekly Product Pulse + Customer Clarification — {explainer.identified_fee_issue}"
    scope_line = (
        f"Below is the Voice of Customer product brief covering {intelligence.total_reviews:,} public reviews "
        f"({intelligence.date_range_start} to {intelligence.date_range_end}), alongside the updated support fee snippet."
        if intelligence
        else "Below is this week's Voice of Customer product brief alongside the updated support fee clarification snippet."
    )
    body = "\n\n".join(
        [
            "Team,",
            scope_line,
            "---",
            pulse.markdown,
            "---",
            "### Support Knowledge Snippet",
            explainer.markdown,
        ]
    )
    return EmailDraftPayload(recipients=target_recipients, subject=subject, body=body)
