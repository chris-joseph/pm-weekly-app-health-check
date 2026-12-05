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


def test_dynamic_adaptation_across_distinct_review_pulls(tmp_path: Path) -> None:
    import csv

    elss_csv = tmp_path / "elss_pull.csv"
    with elss_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["review_id", "date", "rating", "thumbs_up", "app_version", "source", "review_text"])
        w.writeheader()
        rows = [
            ("e1", "2026-12-04 10:00:00", 1, 5, "18.28", "csv", "Why is my ELSS mutual fund locked for 3 years and why does exit load apply on switch?"),
            ("e2", "2026-12-03 10:00:00", 2, 3, "18.28", "csv", "Confused about mutual fund Demat vs SOA for SWP and exit load charges when redeeming."),
            ("e3", "2026-12-02 10:00:00", 1, 2, "18.28", "csv", "Stamp duty and ELSS lock-in rules were not clear before starting SIP in Groww ELSS."),
            ("e4", "2026-12-01 10:00:00", 5, 1, "18.28", "csv", "Clean UI and easy mutual fund SIP app with no hidden charges."),
        ]
        for rid, dt, rt, tu, ver, src, txt in rows:
            w.writerow({"review_id": rid, "date": dt, "rating": rt, "thumbs_up": tu, "app_version": ver, "source": src, "review_text": txt})

    intel_elss = analyze_reviews(elss_csv, provider="none")
    pulse_elss = generate_weekly_pulse(intel_elss, report_date="2026-12-05", provider="none")
    exp_elss = generate_fee_explainer(intel_elss, report_date="2026-12-05", provider="none")
    dash_elss = synthesize_dashboard(intel_elss, pulse_elss, exp_elss, provider="none")

    assert intel_elss.identified_fee_issue.fee_category == "mf_exit_load_stamp_duty_soa"
    assert any("exit-load" in link or "elss" in link for link in exp_elss.source_links)
    assert any("ELSS" in b or "Exit load" in b or "exit load" in b for b in exp_elss.bullets)
    assert evaluate_pipeline(intel_elss, pulse_elss, exp_elss, dash_elss).passed is True
