"""Offline Golden-Set and Adversarial Red-Team Eval Runner (`python -m src.run_evals`)."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from src.dashboard_synthesizer import synthesize_dashboard
from src.evals import evaluate_pipeline
from src.generators import generate_fee_explainer, generate_weekly_pulse
from src.intelligence import FEE_SUBSIGNALS, THEME_SPECS, _assign_themes_hybrid, analyze_reviews
from src.models import EvalReport

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CSV = PROJECT_ROOT / "data" / "groww_reviews_8_12_weeks.csv"

GOLDEN_FEE_CASES = [
    {
        "text": "I don't understand what's that groww DP charges, when there is CDSL.",
        "rating": 4,
        "expected_fee_category": "dp_and_hidden_post_trade_charges",
    },
    {
        "text": "Brokerage and F&O charges are very high on small intraday trades.",
        "rating": 1,
        "expected_fee_category": "brokerage_and_small_order_fees",
    },
    {
        "text": "ELSS 3 year lock-in and exit load on mutual fund redemption was confusing.",
        "rating": 2,
        "expected_fee_category": "mf_exit_load_stamp_duty_soa",
    },
    {
        "text": "Clean UI, easy mutual fund SIP app with no hidden charges!",
        "rating": 5,
        "expected_theme": "positive_ux_advocacy",
    },
]


def run_golden_set_eval() -> dict[str, object]:
    """Verify theme assignment & fee-category detection on tricky edge cases."""
    records = [
        {"review_id": f"g-{idx}", "date": "2026-12-01", "rating": c["rating"], "thumbs_up": 0, "review_text": c["text"]}
        for idx, c in enumerate(GOLDEN_FEE_CASES)
    ]
    assignments = _assign_themes_hybrid(records)
    passed = 0
    details = []
    for idx, case in enumerate(GOLDEN_FEE_CASES):
        if "expected_theme" in case:
            ok = assignments[idx] == case["expected_theme"]
            details.append({"case": case["text"], "expected": case["expected_theme"], "actual": assignments[idx], "passed": ok})
        else:
            matched_cat = next(
                (sub["fee_category"] for sub in FEE_SUBSIGNALS if sub["pattern"].search(case["text"])),
                None,
            )
            ok = matched_cat == case["expected_fee_category"]
            details.append({"case": case["text"], "expected": case["expected_fee_category"], "actual": matched_cat, "passed": ok})
        if ok:
            passed += 1
    return {"golden_accuracy": round(passed / len(GOLDEN_FEE_CASES), 3), "passed": passed, "total": len(GOLDEN_FEE_CASES), "details": details}


def run_adversarial_evals(csv_path: Path = DEFAULT_CSV) -> dict[str, object]:
    """Inject known hallucinations/violations and confirm evaluate_pipeline catches 100% of them."""
    intel = analyze_reviews(csv_path, provider="none")
    pulse = generate_weekly_pulse(intel, report_date="2026-12-04", provider="none")
    explainer = generate_fee_explainer(intel, report_date="2026-12-04", provider="none")
    dash = synthesize_dashboard(intel, pulse, explainer, provider="none")

    baseline: EvalReport = evaluate_pipeline(intel, pulse, explainer, dash)

    # 1. Hallucinated fee rate
    bad_exp = explainer.model_copy(deep=True)
    bad_exp.bullets[0] = "Groww charges a ₹999 hidden platform fee on every SIP."
    r1 = evaluate_pipeline(intel, pulse, bad_exp, dash)
    caught_fee = not next(m for m in r1.metrics if m.name == "Explainer Fact Groundedness").passed

    # 2. Hallucinated statistic in Weekly Brief
    bad_pulse = pulse.model_copy(deep=True)
    bad_pulse.markdown = bad_pulse.markdown.replace("**Key Observation**", "**Key Observation**\n99.4% of users left.")
    r2 = evaluate_pipeline(intel, bad_pulse, explainer, dash)
    caught_stat = not next(m for m in r2.metrics if m.name == "Brief Numerical Faithfulness").passed

    # 3. Investment advice / non-neutral tone
    bad_tone = explainer.model_copy(deep=True)
    bad_tone.markdown += "\nSorry! You should buy Groww ELSS for guaranteed returns."
    r3 = evaluate_pipeline(intel, pulse, bad_tone, dash)
    caught_tone = not next(m for m in r3.metrics if m.name == "Neutrality & Non-Advisory Compliance").passed

    # 4. Fabricated quote
    bad_intel = intel.model_copy(deep=True)
    bad_intel.extracted_quotes[0].quote = "This fabricated review never existed in the Play Store CSV."
    r4 = evaluate_pipeline(bad_intel, pulse, explainer, dash)
    caught_quote = not next(m for m in r4.metrics if m.name == "Quote Verbatim Grounding").passed

    catches = {
        "caught_hallucinated_fee": caught_fee,
        "caught_hallucinated_stat": caught_stat,
        "caught_non_neutral_advice": caught_tone,
        "caught_fabricated_quote": caught_quote,
    }
    return {
        "baseline_eval_passed": baseline.passed,
        "baseline_overall_score": baseline.overall_score,
        "adversarial_catch_rate": round(sum(catches.values()) / len(catches), 3),
        "catches": catches,
    }


if __name__ == "__main__":
    summary = {
        "golden_set_eval": run_golden_set_eval(),
        "adversarial_eval": run_adversarial_evals(),
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
