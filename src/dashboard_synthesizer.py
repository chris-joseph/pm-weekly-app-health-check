"""Dynamic Dashboard Synthesis Agent: KPI impacts, Common Wins/Issues, and Action Matrix."""

from __future__ import annotations

import json

from src.llm_client import chat_json, resolve_llm_config
from src.models import (
    ActionPriorityItem,
    DashboardSynthesis,
    FeeExplainer,
    IssueOrWinItem,
    KpiImpactItem,
    ReviewIntelligenceResult,
    WeeklyProductPulse,
)


def _pick_theme_quote(intel: ReviewIntelligenceResult, theme_name: str, prefer_positive: bool) -> str:
    """Find a real verbatim quote from current_week, extracted_quotes, or recent_reviews matching a theme."""
    quote_pools = list(intel.extracted_quotes)
    if intel.current_week is not None:
        quote_pools = list(intel.current_week.extracted_quotes) + quote_pools
    for q in quote_pools:
        if q.theme == theme_name and ((q.rating >= 4) if prefer_positive else (q.rating <= 3)):
            return q.quote
    candidates = [
        r for r in intel.recent_reviews
        if r.theme == theme_name and ((r.rating >= 4) if prefer_positive else (r.rating <= 2))
    ]
    if candidates:
        return max(candidates, key=lambda r: len(r.review_text)).review_text
    if prefer_positive:
        pos = [r for r in intel.recent_reviews if r.rating >= 4]
        if pos:
            return max(pos, key=lambda r: len(r.review_text)).review_text
    else:
        neg = [r for r in intel.recent_reviews if r.rating <= 2]
        if neg:
            return max(neg, key=lambda r: len(r.review_text)).review_text
    return quote_pools[0].quote


def _deterministic_synthesis(
    intel: ReviewIntelligenceResult,
    pulse: WeeklyProductPulse,
) -> DashboardSynthesis:
    """Data-driven baseline synthesis built strictly from this pull's themes and quotes."""
    fee_issue = intel.identified_fee_issue
    pos_themes = sorted([t for t in intel.themes if t.avg_rating >= 3.5], key=lambda t: t.review_count, reverse=True)
    neg_themes = sorted([t for t in intel.themes if t.avg_rating < 3.5], key=lambda t: t.negative_count, reverse=True)

    wins: list[IssueOrWinItem] = []
    for t in pos_themes[:1]:
        wins.append(
            IssueOrWinItem(
                title=t.name,
                count=t.review_count,
                avg_rating=t.avg_rating,
                summary=f"{t.share_pct}% of reviews in this window ({t.review_count} total) highlight {', '.join(t.top_keywords[:3]) or 'positive usability'}.",
                sample_quote=_pick_theme_quote(intel, t.name, prefer_positive=True),
            )
        )

    mf_positive_reviews = [
        r for r in intel.recent_reviews
        if r.rating >= 4 and ("sip" in r.review_text.lower() or "mutual" in r.review_text.lower())
    ]
    if mf_positive_reviews:
        mf_avg = round(sum(r.rating for r in mf_positive_reviews) / len(mf_positive_reviews), 2)
        mf_quote = max(mf_positive_reviews, key=lambda r: len(r.review_text)).review_text
        wins.append(
            IssueOrWinItem(
                title="Recent Mutual Fund & SIP Advocacy",
                count=len(mf_positive_reviews),
                avg_rating=mf_avg,
                summary=f"{len(mf_positive_reviews)} recent 4–5★ reviews specifically mention SIP or mutual fund investing.",
                sample_quote=mf_quote,
            )
        )

    issues: list[IssueOrWinItem] = []
    for t in neg_themes[:2]:
        issues.append(
            IssueOrWinItem(
                title=t.name,
                count=t.review_count,
                avg_rating=t.avg_rating,
                summary=f"{t.negative_count} negative (≤2★) reviews citing {', '.join(t.top_keywords[:3]) or 'product friction'}.",
                sample_quote=_pick_theme_quote(intel, t.name, prefer_positive=False),
            )
        )

    fee_quote = (
        fee_issue.supporting_quotes[0].quote
        if fee_issue.supporting_quotes
        else _pick_theme_quote(intel, "Fees, Brokerage & Unexpected Charges", prefer_positive=False)
    )
    fee_theme = next((t for t in intel.themes if t.theme_id == "fees_brokerage_charges"), None)
    issues.append(
        IssueOrWinItem(
            title=fee_issue.issue_title,
            count=fee_issue.mention_count,
            avg_rating=fee_theme.avg_rating if fee_theme else 2.0,
            summary=fee_issue.summary,
            sample_quote=fee_quote,
        )
    )

    top_neg_1 = neg_themes[0] if neg_themes else None
    top_neg_2 = neg_themes[1] if len(neg_themes) > 1 else None
    total_top_neg = (top_neg_1.negative_count if top_neg_1 else 0) + (top_neg_2.negative_count if top_neg_2 else 0)

    kpi_impacts = [
        KpiImpactItem(
            metric="Store Rating Recovery Potential",
            direction="up",
            estimated_impact="Reduce 1–2★ drag",
            affected_volume=f"{total_top_neg} negative reviews",
            rationale=f"Addressing {top_neg_1.name if top_neg_1 else 'top friction'} targets the largest concentration of 1–2★ ratings.",
        ),
        KpiImpactItem(
            metric="Fee Confusion Ticket Deflection",
            direction="down",
            estimated_impact="Lower repeat fee queries",
            affected_volume=f"{fee_issue.mention_count} fee mentions ({fee_issue.negative_mention_count} neg)",
            rationale=f"Surfacing official guidance on {fee_issue.issue_title.lower()} reduces post-transaction surprise.",
        ),
        KpiImpactItem(
            metric="Order & Flow Completion",
            direction="up",
            estimated_impact="Higher conversion stability",
            affected_volume=f"{top_neg_1.review_count if top_neg_1 else 0} theme reviews",
            rationale="Resolving top-reported reliability and pre-confirmation friction protects active investor flows.",
        ),
        KpiImpactItem(
            metric="Support First-Contact Resolution",
            direction="up",
            estimated_impact="Faster issue closure",
            affected_volume=f"{top_neg_2.review_count if top_neg_2 else fee_issue.mention_count} reviews",
            rationale="Equipping support teams with the verified fee snippet reduces escalation back-and-forth.",
        ),
    ]

    matrix = [
        ActionPriorityItem(
            action=act,
            owner="Product & Ops",
            impact="High" if idx < 2 else "Medium-High",
            effort="Low" if idx == 0 else "Medium",
        )
        for idx, act in enumerate(pulse.action_ideas[:3])
    ]

    cw = intel.current_week
    headline = (
        f"{intel.total_reviews:,} Reviews ({intel.date_range_start}–{intel.date_range_end}) | This Week: {cw.total_reviews} Reviews ({cw.happy_pct}% Happy · {cw.sad_pct}% Sad)"
        if cw is not None
        else f"{intel.total_reviews:,} Reviews ({intel.date_range_start}–{intel.date_range_end}) — {fee_issue.issue_title}"
    )

    return DashboardSynthesis(
        headline=headline,
        executive_summary=pulse.key_observation,
        synthesis_mode="deterministic",
        kpi_impacts=kpi_impacts,
        common_wins=wins,
        common_issues=issues[:3],
        action_matrix=matrix,
    )


def synthesize_dashboard(
    intelligence: ReviewIntelligenceResult,
    pulse: WeeklyProductPulse,
    explainer: FeeExplainer,
    provider: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
) -> DashboardSynthesis:
    """Use an LLM agent to dynamically synthesize headline, KPIs, wins/issues, and action matrix."""
    base = _deterministic_synthesis(intelligence, pulse)
    llm_cfg = resolve_llm_config(provider_override=provider, api_key_override=api_key, model_override=model)
    if llm_cfg is None:
        return base

    # Provide real verbatim quote candidates so LLM never invents quotes
    pos_pool = [
        r.review_text for r in intelligence.recent_reviews if r.rating >= 4 and len(r.review_text.split()) >= 8
    ][:8]
    neg_pool = [
        r.review_text for r in intelligence.recent_reviews if r.rating <= 2 and len(r.review_text.split()) >= 10
    ][:10]
    cw_quotes = (
        [q.quote for q in intelligence.current_week.extracted_quotes]
        + [q.quote for q in intelligence.current_week.identified_fee_issue.supporting_quotes]
        if intelligence.current_week is not None
        else []
    )
    allowed_quotes = set(
        pos_pool
        + neg_pool
        + cw_quotes
        + [q.quote for q in intelligence.extracted_quotes]
        + [q.quote for q in intelligence.identified_fee_issue.supporting_quotes]
    )

    system_prompt = (
        "You are a Product Operations & Analytics AI Agent for Groww (including Groww Mutual Fund ELSS). "
        "Synthesize fresh weekly executive dashboard insights strictly grounded in THIS pull's cluster metrics and quotes. "
        "Any sample_quote you include MUST be copied verbatim from the provided quote pools. Return JSON only."
    )
    user_prompt = json.dumps(
        {
            "total_reviews": intelligence.total_reviews,
            "avg_rating": intelligence.avg_rating,
            "date_window": f"{intelligence.date_range_start} to {intelligence.date_range_end}",
            "current_week": (
                {
                    "window": f"{intelligence.current_week.start_date} to {intelligence.current_week.end_date}",
                    "total_reviews": intelligence.current_week.total_reviews,
                    "happy_pct": intelligence.current_week.happy_pct,
                    "sad_pct": intelligence.current_week.sad_pct,
                    "avg_rating": intelligence.current_week.avg_rating,
                }
                if intelligence.current_week is not None
                else None
            ),
            "themes": [t.model_dump() for t in intelligence.themes],
            "identified_fee_issue": intelligence.identified_fee_issue.model_dump(),
            "positive_quote_pool": pos_pool,
            "negative_quote_pool": neg_pool,
            "pulse_actions": pulse.action_ideas,
            "explainer_bullets": explainer.bullets,
            "required_json_schema": {
                "headline": "concise weekly headline (<=14 words)",
                "executive_summary": "2 concise sentences summarizing sentiment, wins, and top friction in this pull",
                "kpi_impacts": [
                    {
                        "metric": "string",
                        "direction": "up or down",
                        "estimated_impact": "short directional impact phrase",
                        "affected_volume": "exact count from themes/fee_issue",
                        "rationale": "1 concise sentence",
                    }
                ],
                "common_wins": [
                    {
                        "title": "short win title",
                        "count": "integer count from themes/reviews",
                        "avg_rating": "float rating",
                        "summary": "1 concise sentence",
                        "sample_quote": "verbatim quote from positive_quote_pool",
                    }
                ],
                "common_issues": [
                    {
                        "title": "short issue title",
                        "count": "integer count from themes/fee_issue",
                        "avg_rating": "float rating",
                        "summary": "1 concise sentence",
                        "sample_quote": "verbatim quote from negative_quote_pool or supporting_quotes",
                    }
                ],
                "action_matrix": [
                    {
                        "action": "string",
                        "owner": "Product/Eng/Support team",
                        "impact": "High or Medium",
                        "effort": "Low or Medium or High",
                    }
                ],
            },
        },
        ensure_ascii=False,
    )

    try:
        parsed = chat_json(system_prompt, user_prompt, llm_cfg)
        if isinstance(parsed.get("headline"), str) and parsed["headline"].strip():
            base.headline = parsed["headline"].strip()
        if isinstance(parsed.get("executive_summary"), str) and parsed["executive_summary"].strip():
            base.executive_summary = parsed["executive_summary"].strip()

        raw_kpis = parsed.get("kpi_impacts")
        if isinstance(raw_kpis, list) and 2 <= len(raw_kpis) <= 4:
            base.kpi_impacts = [KpiImpactItem.model_validate(item) for item in raw_kpis]

        raw_wins = parsed.get("common_wins")
        if isinstance(raw_wins, list) and 1 <= len(raw_wins) <= 3:
            validated_wins = [IssueOrWinItem.model_validate(item) for item in raw_wins]
            if all(w.sample_quote in allowed_quotes for w in validated_wins):
                base.common_wins = validated_wins

        raw_issues = parsed.get("common_issues")
        if isinstance(raw_issues, list) and 1 <= len(raw_issues) <= 3:
            validated_issues = [IssueOrWinItem.model_validate(item) for item in raw_issues]
            if all(i.sample_quote in allowed_quotes for i in validated_issues):
                base.common_issues = validated_issues

        raw_matrix = parsed.get("action_matrix")
        if isinstance(raw_matrix, list) and len(raw_matrix) == 3:
            base.action_matrix = [ActionPriorityItem.model_validate(item) for item in raw_matrix]

        base.synthesis_mode = f"llm_agent ({llm_cfg.provider}:{llm_cfg.model})"
    except Exception:
        pass

    return base
