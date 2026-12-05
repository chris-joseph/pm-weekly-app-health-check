"""Tests for inline pipeline evals, golden-set fee detection, and adversarial red-teaming."""

from pathlib import Path

from src.dashboard_synthesizer import synthesize_dashboard
from src.evals import evaluate_pipeline
from src.generators import generate_fee_explainer, generate_weekly_pulse
from src.intelligence import analyze_reviews
from src.run_evals import run_adversarial_evals, run_golden_set_eval

DATA_SAMPLE = Path(__file__).resolve().parent.parent / "data" / "reviews_sample.csv"


def test_inline_evals_pass_on_valid_sample_run() -> None:
    intel = analyze_reviews(DATA_SAMPLE, provider="none")
    pulse = generate_weekly_pulse(intel, report_date="2026-12-04", provider="none")
    explainer = generate_fee_explainer(intel, report_date="2026-12-04", provider="none")
    dash = synthesize_dashboard(intel, pulse, explainer, provider="none")

    report = evaluate_pipeline(intel, pulse, explainer, dash)
    assert report.passed is True
    assert report.overall_score == 1.0
    assert len(report.metrics) == 6


def test_golden_set_and_adversarial_evals() -> None:
    golden = run_golden_set_eval()
    assert golden["golden_accuracy"] == 1.0

    adv = run_adversarial_evals(DATA_SAMPLE)
    assert adv["baseline_eval_passed"] is True
    assert adv["adversarial_catch_rate"] == 1.0
    assert all(adv["catches"].values())
