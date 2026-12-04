"""End-to-end CLI orchestrator backed by LangGraph + Autonomous Verifier Agent."""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from src.graph import run_verified_workflow
from src.models import ReviewIntelligenceResult, VerificationReport, WeeklyProductPulse
from src.validators import parse_mailing_list

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CSV = PROJECT_ROOT / "data" / "groww_reviews_8_12_weeks.csv"
DEFAULT_MAILING_LIST = "product-team@groww-pulse.local, support-ops@groww-pulse.local"


def run_pipeline(
    csv_path: Path,
    recipients: list[str],
    report_date: str | None = None,
    provider: str | None = None,
) -> None:
    today = report_date or date.today().isoformat()

    print(f"[LangGraph] Running autonomous verified pipeline on {csv_path}...")
    thread_id, state = run_verified_workflow(
        csv_path=csv_path,
        report_date=today,
        recipients=recipients,
        provider=provider,
    )

    intel = ReviewIntelligenceResult.model_validate(state["intelligence"])
    pulse = WeeklyProductPulse.model_validate(state["pulse"])
    report = VerificationReport.model_validate(state["verification_report"])

    print(f"  - Thread ID: {thread_id}")
    print(f"  - Mode: {intel.mode}")
    print(f"  - Top 3 Themes: {[t.name for t in intel.top_3_themes]}")
    print(f"  - Identified Fee Issue: {intel.identified_fee_issue.issue_title}")
    print(f"  - Weekly Pulse ({pulse.word_count} words) -> deliverables/weekly_product_pulse.md")
    print(f"  - Fee Explainer ({len(state['explainer']['bullets'])} bullets) -> deliverables/fee_explainer.md")

    print("\n" + "=" * 70)
    print(f"VERIFIER AGENT DECISION: {'APPROVED' if report.approved else 'REJECTED'} ({report.verifier_mode})")
    print("=" * 70)
    print(f"Confidence: {report.confidence} | Reasoning: {report.reasoning}")
    for chk in report.checks:
        icon = "PASS" if chk.passed else "FAIL"
        print(f"  [{icon}] {chk.name}: {chk.detail}")

    print(f"\n[Final Status] {state.get('status')}")
    print(json.dumps(state.get("mcp_result"), indent=2, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description="Run autonomous Verifier-Agent Groww Pulse workflow.")
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV, help="Path to public reviews CSV.")
    parser.add_argument("--date", type=str, default=None, help="Override YYYY-MM-DD report date.")
    parser.add_argument(
        "--recipients",
        type=str,
        default=DEFAULT_MAILING_LIST,
        help="Comma-separated mailing list recipients.",
    )
    parser.add_argument(
        "--provider",
        type=str,
        default=None,
        help="LLM provider override (openrouter, groq, deepseek, gemini, openai, none).",
    )
    args = parser.parse_args()

    run_pipeline(
        csv_path=args.csv,
        recipients=parse_mailing_list(args.recipients),
        report_date=args.date,
        provider=args.provider,
    )


if __name__ == "__main__":
    main()
