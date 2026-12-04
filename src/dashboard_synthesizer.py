"""LLM Dashboard Synthesis Agent: KPI impacts, Common Wins/Issues, and Action Matrix."""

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


def _deterministic_synthesis(
    intel: ReviewIntelligenceResult,
    pulse: WeeklyProductPulse,
) -> DashboardSynthesis:
    """Grounded deterministic dashboard synthesis when offline or as baseline."""
    by_id = {t.theme_id: t for t in intel.themes}
    pos_theme = by_id.get("positive_ux_advocacy")
    rel_theme = by_id.get("app_reliability_execution")
    sup_theme = by_id.get("support_trust")
    fee_theme = by_id.get("fees_brokerage_charges")
    ops_theme = by_id.get("payments_mf_ops")
    fee_issue = intel.identified_fee_issue

    pos_quote = next(
        (q.quote for q in intel.extracted_quotes if q.rating >= 4),
        "Clean UI and simple SIP/investing experience praised by long-term users.",
    )
    rel_quote = next(
        (q.quote for q in intel.extracted_quotes if "App Reliability" in q.theme),
        "Reports of T-PIN/order loading delays during active market sessions.",
    )
    sup_quote = next(
        (q.quote for q in intel.extracted_quotes if "Support" in q.theme),
        "Users highlight disconnects between AI chatbot responses and live agent tickets.",
    )
    fee_quote = (
        fee_issue.supporting_quotes[0].quote
        if fee_issue.supporting_quotes
        else "Users question unexpected post-trade DP/CDSL and statutory deductions."
    )

    wins: list[IssueOrWinItem] = []
    if pos_theme:
        wins.append(
            IssueOrWinItem(
                title="Beginner-Friendly UI & Portfolio Tracking",
                count=pos_theme.review_count,
                avg_rating=pos_theme.avg_rating,
                summary=f"{pos_theme.share_pct}% of all reviews praise Groww's clean interface, zero AMC, and simple SIP/investing flows.",
                sample_quote=pos_quote,
            )
        )
    mf_positive_reviews = [
        r
        for r in intel.recent_reviews
        if r.rating >= 4 and ("sip" in r.review_text.lower() or "mutual" in r.review_text.lower())
    ]
    if mf_positive_reviews:
        mf_avg = round(sum(r.rating for r in mf_positive_reviews) / len(mf_positive_reviews), 2)
        mf_quote = max(mf_positive_reviews, key=lambda r: len(r.review_text)).review_text
        wins.append(
            IssueOrWinItem(
                title="Direct Mutual Funds & SIP Experience",
                count=len(mf_positive_reviews),
                avg_rating=mf_avg,
                summary="Recent 4–5★ reviewers highlight smooth SIP tracking and direct mutual fund management.",
                sample_quote=mf_quote,
            )
        )

    issues: list[IssueOrWinItem] = []
    if rel_theme:
        issues.append(
            IssueOrWinItem(
                title="Order Execution, T-PIN & Chart Latency",
                count=rel_theme.review_count,
                avg_rating=rel_theme.avg_rating,
                summary=f"{rel_theme.negative_count} negative reviews cite app freezes, slow T-PIN loading, or delayed execution during market hours.",
                sample_quote=rel_quote,
            )
        )
    if sup_theme:
        issues.append(
            IssueOrWinItem(
                title="AI Bot-to-Agent Handoff & Ticket Resolution",
                count=sup_theme.review_count,
                avg_rating=sup_theme.avg_rating,
                summary=f"Lowest-rated cluster ({sup_theme.avg_rating}★): contradictory answers between automated bot and live agents.",
                sample_quote=sup_quote,
            )
        )
    if fee_theme:
        issues.append(
            IssueOrWinItem(
                title=fee_issue.issue_title,
                count=fee_issue.mention_count,
                avg_rating=fee_theme.avg_rating,
                summary=f"{fee_issue.negative_mention_count}/{fee_issue.mention_count} negative mentions around DP/CDSL sell charges and contract-note deductions.",
                sample_quote=fee_quote,
            )
        )
    elif ops_theme:
        issues.append(
            IssueOrWinItem(
                title="Mandates, Withdrawals & MF SOA/Demat Friction",
                count=ops_theme.review_count,
                avg_rating=ops_theme.avg_rating,
                summary="Users report confusion over Demat vs. SOA mutual fund SWP flows and bank settlement timelines.",
                sample_quote=ops_theme.description,
            )
        )

    kpi_impacts = [
        KpiImpactItem(
            metric="Play Store Rating Recovery",
            direction="up",
            estimated_impact="+0.25 to +0.40★ potential",
            affected_volume=f"{(rel_theme.negative_count if rel_theme else 0) + (sup_theme.negative_count if sup_theme else 0)} 1–2★ reviews",
            rationale="Resolving T-PIN/order latency and live support escalation addresses the two largest 1★ drivers.",
        ),
        KpiImpactItem(
            metric="Fee-Related Support Ticket Deflection",
            direction="down",
            estimated_impact="20%–35% ticket reduction",
            affected_volume=f"{fee_theme.review_count if fee_theme else fee_issue.mention_count} fee reviews",
            rationale="Deploying the pre-order fee tooltip and standardized DP/ELSS FAQ snippet reduces post-sell surprise.",
        ),
        KpiImpactItem(
            metric="Sell & Redemption Conversion",
            direction="up",
            estimated_impact="+4%–8% flow completion",
            affected_volume=f"{fee_issue.mention_count} DP/post-trade mentions",
            rationale="Upfront breakdown of ₹3.50/₹3.25 CDSL + ₹16.50 Groww DP + GST prevents abandonment & trust drop.",
        ),
        KpiImpactItem(
            metric="Support First-Contact Resolution",
            direction="up",
            estimated_impact="+15%–25% FCR",
            affected_volume=f"{sup_theme.review_count if sup_theme else 0} support mentions",
            rationale="Aligning AI bot responses with official Groww pricing/ELSS rules eliminates contradictory guidance.",
        ),
    ]

    owners = ["Trading & Core App", "Pricing & Checkout UX", "Support & AI Ops"]
    impacts = ["High", "High", "Medium-High"]
    efforts = ["Medium", "Low", "Medium"]
    matrix = [
        ActionPriorityItem(
            action=act,
            owner=owners[idx % len(owners)],
            impact=impacts[idx % len(impacts)],
            effort=efforts[idx % len(efforts)],
        )
        for idx, act in enumerate(pulse.action_ideas[:3])
    ]

    return DashboardSynthesis(
        headline=f"{intel.total_reviews:,} Groww Reviews Analyzed — {fee_issue.issue_title}",
        executive_summary=pulse.key_observation,
        synthesis_mode="deterministic",
        kpi_impacts=kpi_impacts,
        common_wins=wins,
        common_issues=issues,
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
    """Use an LLM agent (with deterministic baseline) to synthesize executive dashboard KPIs & insights."""
    base = _deterministic_synthesis(intelligence, pulse)
    llm_cfg = resolve_llm_config(provider_override=provider, api_key_override=api_key, model_override=model)
    if llm_cfg is None:
        return base

    system_prompt = (
        "You are a Product Operations & Analytics AI Agent for Groww (including Groww Mutual Fund ELSS). "
        "Synthesize concise executive dashboard fields strictly grounded in the provided cluster metrics and quotes. "
        "Do not fabricate review counts or quotes. Return JSON only."
    )
    user_prompt = json.dumps(
        {
            "total_reviews": intelligence.total_reviews,
            "avg_rating": intelligence.avg_rating,
            "date_window": f"{intelligence.date_range_start} to {intelligence.date_range_end}",
            "themes": [t.model_dump() for t in intelligence.themes],
            "identified_fee_issue": intelligence.identified_fee_issue.model_dump(),
            "pulse_actions": pulse.action_ideas,
            "explainer_bullets": explainer.bullets,
            "required_json_schema": {
                "headline": "concise dashboard title (<=14 words)",
                "executive_summary": "2 concise sentences summarizing sentiment, wins, and top friction",
                "kpi_impacts": [
                    {
                        "metric": "string",
                        "direction": "up or down",
                        "estimated_impact": "short directional range",
                        "affected_volume": "exact count from themes/fee_issue",
                        "rationale": "1 concise sentence",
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

        raw_matrix = parsed.get("action_matrix")
        if isinstance(raw_matrix, list) and len(raw_matrix) == 3:
            base.action_matrix = [ActionPriorityItem.model_validate(item) for item in raw_matrix]

        base.synthesis_mode = f"llm_agent ({llm_cfg.provider}:{llm_cfg.model})"
    except Exception:
        pass

    return base
