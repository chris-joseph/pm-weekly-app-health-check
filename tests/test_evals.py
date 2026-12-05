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


def test_weekly_email_scope_and_happy_sad_trends(tmp_path: Path) -> None:
    import csv
    from datetime import datetime, timedelta
    from src.generators import build_email_draft_payload

    multi_csv = tmp_path / "multi_week.csv"
    with multi_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["review_id", "date", "rating", "thumbs_up", "app_version", "source", "review_text"])
        w.writeheader()
        base_dt = datetime(2026, 12, 3, 10, 0, 0)
        # Prior week (16 reviews, days -13..-7): mostly 5-star smooth SIP
        for idx in range(16):
            dt = (base_dt - timedelta(days=7 + (idx % 6))).strftime("%Y-%m-%d %H:%M:%S")
            w.writerow({
                "review_id": f"prior_{idx}",
                "date": dt,
                "rating": 5 if idx < 13 else 2,
                "thumbs_up": 1,
                "app_version": "18.25",
                "source": "csv",
                "review_text": "Clean mutual fund SIP interface and fast execution." if idx < 13 else "App lagged slightly before market close.",
            })
        # Current week (20 reviews, days -6..0): mostly brokerage/fee complaints so week issue differs from prior
        for idx in range(20):
            dt = (base_dt - timedelta(days=idx % 7)).strftime("%Y-%m-%d %H:%M:%S")
            is_bad = idx < 12
            w.writerow({
                "review_id": f"curr_{idx}",
                "date": dt,
                "rating": 1 if is_bad else 5,
                "thumbs_up": 4 if is_bad else 1,
                "app_version": "18.28",
                "source": "csv",
                "review_text": (
                    "Brokerage ₹20 on small ₹250 equity delivery order felt excessive without clear warning."
                    if is_bad
                    else "Great mutual fund SIP tracking and portfolio view this week."
                ),
            })

    intel = analyze_reviews(multi_csv, provider="none")
    assert intel.total_reviews == 36
    assert intel.current_week is not None
    cw = intel.current_week
    assert cw.total_reviews == 20
    assert cw.start_date == "2026-11-27"
    assert cw.end_date == "2026-12-03"
    assert cw.happy_count == 8
    assert cw.sad_count == 12
    assert cw.wow_volume_delta == 4
    assert cw.wow_sad_pct_delta > 0

    for wp in intel.weekly_trends:
        assert wp.happy_count + wp.sad_count + wp.neutral_count == wp.review_count
        assert abs((wp.happy_pct + wp.sad_pct) - (((wp.happy_count + wp.sad_count) / wp.review_count) * 100)) < 0.25

    pulse = generate_weekly_pulse(intel, report_date="2026-12-04", provider="none")
    explainer = generate_fee_explainer(intel, report_date="2026-12-04", provider="none")
    dash = synthesize_dashboard(intel, pulse, explainer, provider="none")
    email = build_email_draft_payload(pulse, explainer, intelligence=intel)

    # Email and pulse must reflect this week's 20 reviews & dates, NOT the 36-review cumulative sum
    assert "20 reviews" in pulse.markdown
    assert "2026-11-27 to 2026-12-03" in email.subject
    assert "20 reviews" in email.body
    assert "36 reviews" not in email.body
    assert evaluate_pipeline(intel, pulse, explainer, dash).passed is True

