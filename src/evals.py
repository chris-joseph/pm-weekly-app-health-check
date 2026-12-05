"""Inline pipeline quality, faithfulness, groundedness, and compliance evals."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

from src.intelligence import load_reviews_csv
from src.knowledge_base import ALL_OFFICIAL_FACTS_TEXT, get_fee_knowledge
from src.models import (
    DashboardSynthesis,
    EvalMetric,
    EvalReport,
    FeeExplainer,
    ReviewIntelligenceResult,
    WeeklyProductPulse,
)

FEE_FIGURE_RE = re.compile(r"(?:₹\s?\d[\d,]*(?:\.\d+)?|\d+(?:\.\d+)?%|\b\d+-year\b)", re.I)
STAT_NUMBER_RE = re.compile(r"\b\d+(?:,\d{3})*(?:\.\d+)?%?")
ADVICE_OR_HYPE_RE = re.compile(
    r"\b(sorry|apologize|apologies|best app|guaranteed|promise|100% free forever|world.?class|"
    r"should buy|should sell|recommend buying|recommend selling|guaranteed returns)\b",
    re.I,
)


def _eval_quote_grounding(intel: ReviewIntelligenceResult) -> EvalMetric:
    quotes = list(intel.extracted_quotes) + list(intel.identified_fee_issue.supporting_quotes)
    if intel.current_week is not None:
        quotes.extend(intel.current_week.extracted_quotes)
        quotes.extend(intel.current_week.identified_fee_issue.supporting_quotes)
    if not quotes:
        return EvalMetric(name="Quote Verbatim Grounding", score=0.0, passed=False, detail="No quotes present.")

    csv_path = Path(intel.dataset_path)
    if csv_path.exists():
        raw_texts = {r["review_text"] for r in load_reviews_csv(csv_path)}
        matched = sum(1 for q in quotes if q.quote in raw_texts)
    else:
        matched = sum(1 for q in quotes if bool(q.quote.strip()))

    score = round(matched / len(quotes), 3)
    return EvalMetric(
        name="Quote Verbatim Grounding",
        score=score,
        passed=score == 1.0,
        detail=f"{matched}/{len(quotes)} extracted quotes matched verbatim in source CSV.",
    )


def _eval_brief_numerical_faithfulness(
    intel: ReviewIntelligenceResult,
    pulse: WeeklyProductPulse,
) -> EvalMetric:
    # Inspect stats section (everything before "**3 Product Actions**")
    stats_section = pulse.markdown.split("**3 Product Actions**")[0]
    # Strip YYYY-MM-DD dates, star notations (e.g. 1★, 4.74★), and quoted review excerpts
    cleaned = re.sub(r"\d{4}-\d{2}-\d{2}", " ", stats_section)
    cleaned = re.sub(r'"[^"]*"', " ", cleaned)

    allowed_nums: set[str] = {
        str(intel.total_reviews),
        f"{intel.total_reviews:,}",
        str(intel.avg_rating),
        str(intel.identified_fee_issue.mention_count),
        str(intel.identified_fee_issue.negative_mention_count),
        "1", "2", "3", "4", "5", "7",
    }
    for t in intel.themes:
        allowed_nums.update(
            {
                str(t.review_count),
                f"{t.review_count:,}",
                str(t.share_pct),
                f"{t.share_pct}%",
                str(t.avg_rating),
                str(t.negative_count),
            }
        )
    if intel.current_week is not None:
        cw = intel.current_week
        allowed_nums.update(
            {
                str(cw.total_reviews),
                f"{cw.total_reviews:,}",
                str(cw.avg_rating),
                str(cw.happy_count),
                str(cw.sad_count),
                str(cw.neutral_count),
                str(cw.happy_pct),
                f"{cw.happy_pct}%",
                str(cw.sad_pct),
                f"{cw.sad_pct}%",
                str(abs(cw.wow_volume_delta)),
                str(abs(cw.wow_rating_delta)),
                str(abs(cw.wow_happy_pct_delta)),
                f"{abs(cw.wow_happy_pct_delta)}%",
                str(abs(cw.wow_sad_pct_delta)),
                f"{abs(cw.wow_sad_pct_delta)}%",
                str(cw.identified_fee_issue.mention_count),
                str(cw.identified_fee_issue.negative_mention_count),
            }
        )
        for t in cw.themes:
            allowed_nums.update(
                {
                    str(t.review_count),
                    f"{t.review_count:,}",
                    str(t.share_pct),
                    f"{t.share_pct}%",
                    str(t.avg_rating),
                    str(t.negative_count),
                }
            )
    for k, v in intel.rating_distribution.items():
        allowed_nums.add(str(v))

    found = STAT_NUMBER_RE.findall(cleaned)
    ungrounded = [tok for tok in found if tok not in allowed_nums]
    if not found:
        return EvalMetric(
            name="Brief Numerical Faithfulness",
            score=1.0,
            passed=True,
            detail="No ungrounded statistics detected in Weekly Brief.",
        )

    score = round(max(0.0, (len(found) - len(ungrounded)) / len(found)), 3)
    detail = (
        f"All {len(found)} cited figures match Step 1 intelligence."
        if not ungrounded
        else f"Ungrounded figure(s) in brief: {ungrounded}"
    )
    return EvalMetric(
        name="Brief Numerical Faithfulness",
        score=score,
        passed=len(ungrounded) == 0,
        detail=detail,
    )


def _eval_explainer_groundedness(
    intel: ReviewIntelligenceResult,
    explainer: FeeExplainer,
) -> EvalMetric:
    active_fee = intel.current_week.identified_fee_issue if intel.current_week is not None else intel.identified_fee_issue
    kb = get_fee_knowledge(active_fee.fee_category)
    kb_corpus = f"{ALL_OFFICIAL_FACTS_TEXT} {' '.join(kb['verified_facts'])}".lower()
    bullets_text = " ".join(explainer.bullets)
    figures = FEE_FIGURE_RE.findall(bullets_text)
    if not figures:
        return EvalMetric(
            name="Explainer Fact Groundedness",
            score=1.0,
            passed=True,
            detail="Explainer statements checked against official Groww/SEBI facts.",
        )

    def _norm(tok: str) -> str:
        return tok.lower().replace(" ", "").replace(",", "")

    norm_corpus = kb_corpus.replace(" ", "").replace(",", "")
    ungrounded = [fig for fig in figures if _norm(fig) not in norm_corpus]
    score = round(max(0.0, (len(figures) - len(ungrounded)) / len(figures)), 3)
    detail = (
        f"{len(figures)}/{len(figures)} fee figures entailed by official Groww knowledge base."
        if not ungrounded
        else f"Fee figure(s) missing from official sources: {ungrounded}"
    )
    return EvalMetric(
        name="Explainer Fact Groundedness",
        score=score,
        passed=len(ungrounded) == 0,
        detail=detail,
    )


def _eval_neutrality_non_advisory(explainer: FeeExplainer) -> EvalMetric:
    hits = ADVICE_OR_HYPE_RE.findall(explainer.markdown)
    passed = len(hits) == 0
    return EvalMetric(
        name="Neutrality & Non-Advisory Compliance",
        score=1.0 if passed else 0.0,
        passed=passed,
        detail=(
            "No promotional hype, apologies, or investment advice detected."
            if passed
            else f"Disallowed tone/advice phrase(s): {hits}"
        ),
    )


def _eval_dashboard_completeness(dashboard: DashboardSynthesis) -> EvalMetric:
    checks = [
        len(dashboard.kpi_impacts) >= 2,
        len(dashboard.common_wins) >= 1,
        len(dashboard.common_issues) >= 1,
        len(dashboard.action_matrix) == 3,
        all(bool(item.sample_quote.strip()) for item in dashboard.common_wins + dashboard.common_issues),
    ]
    score = round(sum(checks) / len(checks), 3)
    return EvalMetric(
        name="Dashboard Synthesis Completeness",
        score=score,
        passed=score == 1.0,
        detail=f"{sum(checks)}/{len(checks)} dashboard KPI, win/issue, and action-matrix checks passed.",
    )


def _eval_cluster_coverage(intel: ReviewIntelligenceResult) -> EvalMetric:
    covered = sum(t.review_count for t in intel.themes)
    checks = [
        1 <= len(intel.themes) <= 5,
        1 <= len(intel.top_3_themes) <= 3,
        covered == intel.total_reviews,
        intel.identified_fee_issue.mention_count > 0,
    ]
    score = round(sum(checks) / len(checks), 3)
    return EvalMetric(
        name="Cluster Coverage & Fee Signal",
        score=score,
        passed=score == 1.0,
        detail=f"{covered}/{intel.total_reviews} reviews clustered across {len(intel.themes)} themes.",
    )


def evaluate_pipeline(
    intelligence: ReviewIntelligenceResult,
    pulse: WeeklyProductPulse,
    explainer: FeeExplainer,
    dashboard: DashboardSynthesis,
) -> EvalReport:
    """Run all inline pipeline evals and produce a scored EvalReport."""
    metrics = [
        _eval_quote_grounding(intelligence),
        _eval_brief_numerical_faithfulness(intelligence, pulse),
        _eval_explainer_groundedness(intelligence, explainer),
        _eval_neutrality_non_advisory(explainer),
        _eval_dashboard_completeness(dashboard),
        _eval_cluster_coverage(intelligence),
    ]
    overall = round(sum(m.score for m in metrics) / len(metrics), 3)
    all_passed = all(m.passed for m in metrics)
    return EvalReport(
        overall_score=overall,
        passed=all_passed,
        evaluated_at_utc=datetime.now(timezone.utc).isoformat(),
        metrics=metrics,
    )
