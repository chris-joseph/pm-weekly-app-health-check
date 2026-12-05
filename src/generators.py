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


def _weekly_scope(intelligence: ReviewIntelligenceResult) -> dict:
    """Return current-week 7-day scope when available, falling back to full intelligence."""
    cw = intelligence.current_week
    if cw is not None:
        return {
            "total_reviews": cw.total_reviews,
            "start_date": cw.start_date,
            "end_date": cw.end_date,
            "avg_rating": cw.avg_rating,
            "happy_count": cw.happy_count,
            "sad_count": cw.sad_count,
            "happy_pct": cw.happy_pct,
            "sad_pct": cw.sad_pct,
            "wow_happy_pct_delta": cw.wow_happy_pct_delta,
            "wow_sad_pct_delta": cw.wow_sad_pct_delta,
            "themes": cw.themes,
            "top_3_themes": cw.top_3_themes,
            "extracted_quotes": cw.extracted_quotes,
            "identified_fee_issue": cw.identified_fee_issue,
        }
    total = intelligence.total_reviews or 1
    happy = sum(intelligence.rating_distribution.get(str(s), 0) for s in (4, 5))
    sad = sum(intelligence.rating_distribution.get(str(s), 0) for s in (1, 2))
    return {
        "total_reviews": intelligence.total_reviews,
        "start_date": intelligence.date_range_start,
        "end_date": intelligence.date_range_end,
        "avg_rating": intelligence.avg_rating,
        "happy_count": happy,
        "sad_count": sad,
        "happy_pct": round((happy / total) * 100, 1),
        "sad_pct": round((sad / total) * 100, 1),
        "wow_happy_pct_delta": 0.0,
        "wow_sad_pct_delta": 0.0,
        "themes": intelligence.themes,
        "top_3_themes": intelligence.top_3_themes,
        "extracted_quotes": intelligence.extracted_quotes,
        "identified_fee_issue": intelligence.identified_fee_issue,
    }


def _render_pulse_markdown(
    report_date: str,
    scope: dict,
    observation: str,
    action_ideas: list[str],
    quote_word_cap: int = 18,
) -> str:
    """Render deterministic <=250-word Weekly Product Pulse markdown for the current week."""
    theme_lines = [
        f"- **{t.name}**: {t.review_count} ({t.share_pct}%, avg {t.avg_rating}★)"
        for t in scope["top_3_themes"]
    ]
    quote_lines = [
        f'- ({q.rating}★) "{_clip_quote(q.quote, quote_word_cap)}"'
        for q in scope["extracted_quotes"][:3]
    ]
    action_lines = [f"{idx}. {idea}" for idx, idea in enumerate(action_ideas[:3], start=1)]

    sections = [
        (
            f"**Weekly Product Pulse ({report_date})** | Last 7 days: "
            f"{scope['total_reviews']} reviews ({scope['start_date']} to {scope['end_date']}) | "
            f"Happy {scope['happy_pct']}% · Sad {scope['sad_pct']}%"
        ),
        "",
        "**Top Themes (This Week)**",
        *theme_lines,
        "",
        "**User Quotes (This Week)**",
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
    """Generate a <=250-word Weekly Product Pulse scoped strictly to the current week."""
    today = report_date or date.today().isoformat()
    scope = _weekly_scope(intelligence)
    fee = scope["identified_fee_issue"]
    themes = scope["themes"]
    top_3_themes = scope["top_3_themes"]
    quotes = scope["extracted_quotes"]

    pain_themes = [t for t in themes if t.theme_id != "positive_ux_advocacy"]
    pain_themes.sort(key=lambda t: t.negative_count, reverse=True)
    top_pain = pain_themes[0] if pain_themes else top_3_themes[0]
    second_pain = pain_themes[1] if len(pain_themes) > 1 else top_pain

    top_pos = next((t for t in themes if t.theme_id == "positive_ux_advocacy"), top_3_themes[0])
    default_observation = (
        f"This week ({scope['start_date']} to {scope['end_date']}), {top_pos.name} drives "
        f"{top_pos.share_pct}% of volume ({top_pos.avg_rating}★), while {top_pain.name} "
        f"({top_pain.negative_count} negative, {top_pain.avg_rating}★) and {fee.issue_title} "
        f"({fee.negative_mention_count}/{fee.mention_count} negative) lead friction."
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
            "You are a Product Manager writing an internal Weekly Product Pulse for Groww covering ONLY the latest 7-day week. "
            "Be crisp, analytical, and strictly factual. Do not cite figures outside current_week. Output JSON only."
        )
        user_prompt = json.dumps(
            {
                "current_week": {
                    "window": f"{scope['start_date']} to {scope['end_date']}",
                    "total_reviews": scope["total_reviews"],
                    "avg_rating": scope["avg_rating"],
                    "happy_pct": scope["happy_pct"],
                    "sad_pct": scope["sad_pct"],
                    "wow_happy_pct_delta": scope["wow_happy_pct_delta"],
                    "wow_sad_pct_delta": scope["wow_sad_pct_delta"],
                },
                "top_3_themes": [t.model_dump() for t in top_3_themes],
                "identified_fee_issue": {
                    "title": fee.issue_title,
                    "mentions": fee.mention_count,
                    "negative": fee.negative_mention_count,
                },
                "quotes": [q.quote for q in quotes],
                "requirements": {
                    "key_observation": "1-2 sentences (<=45 words) highlighting this week's Happy vs Sad shift and top friction.",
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
    markdown = _render_pulse_markdown(today, scope, observation, action_ideas, quote_word_cap=18)
    for cap in (14, 10, 8):
        if count_words(markdown) <= 250:
            break
        markdown = _render_pulse_markdown(today, scope, observation, action_ideas, quote_word_cap=cap)

    if count_words(markdown) > 250:
        markdown = _render_pulse_markdown(today, scope, default_observation, default_actions, quote_word_cap=8)

    return WeeklyProductPulse(
        date=today,
        word_count=count_words(markdown),
        markdown=markdown,
        top_themes_summary=[f"{t.name} ({t.review_count}, {t.share_pct}%)" for t in top_3_themes],
        supporting_quotes=quotes,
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
    """Generate a <=6-bullet neutral Fee Explainer for the current week's top fee confusion."""
    today = report_date or date.today().isoformat()
    scope = _weekly_scope(intelligence)
    fee_issue = scope["identified_fee_issue"]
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
                "instructions": "Return 5 to 6 concise, neutral, customer-ready bullet points directly addressing this week's user confusion.",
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
    """Build exact structured payload required for MCP append_to_doc (current-week scoped)."""
    scope = _weekly_scope(intelligence)
    return DocAppendPayload(
        date=pulse.date,
        top_themes=[f"{t.name} ({t.review_count} reviews, {t.share_pct}%)" for t in scope["top_3_themes"]],
        weekly_pulse=pulse.markdown,
        identified_fee_issue=scope["identified_fee_issue"].issue_title,
        explanation_bullets=explainer.bullets,
        source_links=explainer.source_links,
    )


def build_email_draft_payload(
    pulse: WeeklyProductPulse,
    explainer: FeeExplainer,
    recipients: list[str] | None = None,
    intelligence: ReviewIntelligenceResult | None = None,
) -> EmailDraftPayload:
    """Build Recipients, Subject, and Body for MCP create_email_draft (weekly data only, no auto-send)."""
    target_recipients = recipients or [
        "product-team@groww-pulse.local",
        "support-ops@groww-pulse.local",
    ]
    if intelligence is not None:
        scope = _weekly_scope(intelligence)
        subject = (
            f"Weekly Product Pulse ({scope['start_date']} to {scope['end_date']}) — "
            f"{explainer.identified_fee_issue}"
        )
        scope_line = (
            f"Below is this week's Voice of Customer brief covering {scope['total_reviews']:,} reviews "
            f"from the last 7 days ({scope['start_date']} to {scope['end_date']} — "
            f"{scope['happy_pct']}% Happy 4–5★, {scope['sad_pct']}% Sad 1–2★), "
            "alongside the updated support fee snippet."
        )
    else:
        subject = f"Weekly Product Pulse + Customer Clarification — {explainer.identified_fee_issue}"
        scope_line = (
            "Below is this week's Voice of Customer product brief alongside the updated support fee clarification snippet."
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
