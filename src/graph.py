"""LangGraph StateGraph: collect_data -> synthesize -> dashboard -> verifier_agent -> MCP."""

from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any, Literal, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from src.dashboard_synthesizer import synthesize_dashboard
from src.evals import evaluate_pipeline
from src.generators import (
    build_doc_payload,
    build_email_draft_payload,
    generate_fee_explainer,
    generate_weekly_pulse,
)
from src.intelligence import analyze_reviews
from src.mailer import render_email_html
from src.mcp_client import execute_approved_mcp_actions
from src.models import (
    DashboardSynthesis,
    DocAppendPayload,
    EmailDraftPayload,
    EvalReport,
    FeeExplainer,
    ReviewIntelligenceResult,
    WeeklyProductPulse,
)
from src.scrape_reviews import fetch_recent_reviews, write_csv
from src.validators import validate_explainer, validate_intelligence, validate_pulse
from src.verifier_agent import verify_workflow_outputs

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DELIVERABLES_DIR = PROJECT_ROOT / "deliverables"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "checkpoints.sqlite"
DEFAULT_CSV_PATH = PROJECT_ROOT / "data" / "groww_reviews_8_12_weeks.csv"


class WorkflowState(TypedDict, total=False):
    csv_path: str
    scrape_live: bool
    report_date: str
    provider: str | None
    recipients: list[str]
    collection_meta: dict[str, Any]
    intelligence: dict[str, Any]
    pulse: dict[str, Any]
    explainer: dict[str, Any]
    dashboard: dict[str, Any]
    eval_report: dict[str, Any]
    doc_payload: dict[str, Any]
    email_payload: dict[str, Any]
    email_html: str
    verification_report: dict[str, Any]
    approved: bool
    actor: str
    mcp_result: dict[str, Any] | None
    status: str


def _collect_data_node(state: WorkflowState) -> dict[str, Any]:
    target_csv = Path(state.get("csv_path") or DEFAULT_CSV_PATH)
    scrape_live = bool(state.get("scrape_live", False))
    meta: dict[str, Any] = {"source_csv": str(target_csv), "live_scraped": False}

    if scrape_live:
        live_target = DEFAULT_CSV_PATH
        rows, stats = fetch_recent_reviews(weeks=12, max_fetch=3000, min_words=4)
        if rows:
            write_csv(rows, live_target)
            target_csv = live_target
        meta["live_scraped"] = True
        meta["scrape_stats"] = stats

    if not target_csv.exists():
        raise FileNotFoundError(f"Dataset CSV not found: {target_csv}")

    return {"csv_path": str(target_csv), "collection_meta": meta, "status": "data_collected"}


def _intelligence_node(state: WorkflowState) -> dict[str, Any]:
    intel = analyze_reviews(state["csv_path"], provider=state.get("provider"))
    errors = validate_intelligence(intel)
    if errors:
        raise ValueError(f"Step 1 validation failed: {errors}")
    return {"intelligence": intel.model_dump(), "status": "reviews_synthesized"}


def _pulse_node(state: WorkflowState) -> dict[str, Any]:
    intel = ReviewIntelligenceResult.model_validate(state["intelligence"])
    pulse = generate_weekly_pulse(
        intel,
        report_date=state.get("report_date"),
        provider=state.get("provider"),
    )
    errors = validate_pulse(pulse)
    if errors:
        raise ValueError(f"Step 2 validation failed: {errors}")

    DELIVERABLES_DIR.mkdir(parents=True, exist_ok=True)
    (DELIVERABLES_DIR / "weekly_product_pulse.md").write_text(
        pulse.markdown + "\n", encoding="utf-8"
    )
    return {"pulse": pulse.model_dump(), "status": "pulse_generated"}


def _explainer_node(state: WorkflowState) -> dict[str, Any]:
    intel = ReviewIntelligenceResult.model_validate(state["intelligence"])
    pulse = WeeklyProductPulse.model_validate(state["pulse"])
    explainer = generate_fee_explainer(
        intel,
        report_date=state.get("report_date"),
        provider=state.get("provider"),
    )
    errors = validate_explainer(explainer)
    if errors:
        raise ValueError(f"Step 3 validation failed: {errors}")

    DELIVERABLES_DIR.mkdir(parents=True, exist_ok=True)
    (DELIVERABLES_DIR / "fee_explainer.md").write_text(
        explainer.markdown + "\n", encoding="utf-8"
    )

    doc_payload = build_doc_payload(intel, pulse, explainer)
    email_payload = build_email_draft_payload(
        pulse,
        explainer,
        recipients=state.get("recipients"),
        intelligence=intel,
    )
    email_html = render_email_html(
        subject=email_payload.subject,
        pulse_markdown=pulse.markdown,
        explainer_markdown=explainer.markdown,
        recipients=email_payload.recipients,
    )
    return {
        "explainer": explainer.model_dump(),
        "doc_payload": doc_payload.model_dump(),
        "email_payload": email_payload.model_dump(),
        "email_html": email_html,
        "status": "explainer_generated",
    }


def _dashboard_node(state: WorkflowState) -> dict[str, Any]:
    intel = ReviewIntelligenceResult.model_validate(state["intelligence"])
    pulse = WeeklyProductPulse.model_validate(state["pulse"])
    explainer = FeeExplainer.model_validate(state["explainer"])
    dashboard = synthesize_dashboard(
        intelligence=intel,
        pulse=pulse,
        explainer=explainer,
        provider=state.get("provider"),
    )
    return {"dashboard": dashboard.model_dump(), "status": "dashboard_created"}


def _evals_node(state: WorkflowState) -> dict[str, Any]:
    """Run inline quality, faithfulness, groundedness, and neutrality evals."""
    intel = ReviewIntelligenceResult.model_validate(state["intelligence"])
    pulse = WeeklyProductPulse.model_validate(state["pulse"])
    explainer = FeeExplainer.model_validate(state["explainer"])
    dashboard = DashboardSynthesis.model_validate(state["dashboard"])

    eval_report = evaluate_pipeline(
        intelligence=intel,
        pulse=pulse,
        explainer=explainer,
        dashboard=dashboard,
    )
    DELIVERABLES_DIR.mkdir(parents=True, exist_ok=True)
    (DELIVERABLES_DIR / "evals_report.json").write_text(
        json.dumps(eval_report.model_dump(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return {"eval_report": eval_report.model_dump(), "status": "evaluated"}


def _verifier_agent_node(state: WorkflowState) -> dict[str, Any]:
    """Autonomous Verifier Agent checking constraints, evals, tone, grounding, and mailing list."""
    intel = ReviewIntelligenceResult.model_validate(state["intelligence"])
    pulse = WeeklyProductPulse.model_validate(state["pulse"])
    explainer = FeeExplainer.model_validate(state["explainer"])
    doc_payload = DocAppendPayload.model_validate(state["doc_payload"])
    email_payload = EmailDraftPayload.model_validate(state["email_payload"])
    eval_report = EvalReport.model_validate(state["eval_report"]) if state.get("eval_report") else None

    report = verify_workflow_outputs(
        intelligence=intel,
        pulse=pulse,
        explainer=explainer,
        doc_payload=doc_payload,
        email_payload=email_payload,
        eval_report=eval_report,
        provider=state.get("provider"),
    )
    return {
        "verification_report": report.model_dump(),
        "approved": report.approved,
        "actor": f"verifier_agent:{report.verifier_mode}",
        "status": "verified_approved" if report.approved else "verified_rejected",
    }


def _route_after_verification(state: WorkflowState) -> Literal["mcp_execute", "rejected"]:
    return "mcp_execute" if state.get("approved") is True else "rejected"


def _mcp_execute_node(state: WorkflowState) -> dict[str, Any]:
    doc_payload = DocAppendPayload.model_validate(state["doc_payload"])
    email_payload = EmailDraftPayload.model_validate(state["email_payload"])
    mcp_res = execute_approved_mcp_actions(
        doc_payload=doc_payload,
        email_payload=email_payload,
        approved=True,
        actor=state.get("actor", "verifier_agent"),
    )
    return {"mcp_result": mcp_res, "status": "completed"}


def _rejected_node(state: WorkflowState) -> dict[str, Any]:
    doc_payload = DocAppendPayload.model_validate(state["doc_payload"])
    email_payload = EmailDraftPayload.model_validate(state["email_payload"])
    try:
        execute_approved_mcp_actions(
            doc_payload=doc_payload,
            email_payload=email_payload,
            approved=False,
            actor=state.get("actor", "verifier_agent"),
        )
    except PermissionError:
        pass
    issues = (state.get("verification_report") or {}).get("issues", [])
    return {
        "mcp_result": {
            "blocked": True,
            "reason": "Blocked by Verifier Agent",
            "issues": issues,
        },
        "status": "rejected",
    }


def build_workflow_graph(checkpointer: SqliteSaver):
    """Compile the autonomous LangGraph workflow with dashboard synthesis, evals & Verifier Agent."""
    builder = StateGraph(WorkflowState)
    builder.add_node("collect_data", _collect_data_node)
    builder.add_node("intelligence", _intelligence_node)
    builder.add_node("pulse", _pulse_node)
    builder.add_node("explainer", _explainer_node)
    builder.add_node("dashboard_synthesis", _dashboard_node)
    builder.add_node("evals", _evals_node)
    builder.add_node("verifier_agent", _verifier_agent_node)
    builder.add_node("mcp_execute", _mcp_execute_node)
    builder.add_node("rejected", _rejected_node)

    builder.add_edge(START, "collect_data")
    builder.add_edge("collect_data", "intelligence")
    builder.add_edge("intelligence", "pulse")
    builder.add_edge("pulse", "explainer")
    builder.add_edge("explainer", "dashboard_synthesis")
    builder.add_edge("dashboard_synthesis", "evals")
    builder.add_edge("evals", "verifier_agent")
    builder.add_conditional_edges(
        "verifier_agent",
        _route_after_verification,
        {"mcp_execute": "mcp_execute", "rejected": "rejected"},
    )
    builder.add_edge("mcp_execute", END)
    builder.add_edge("rejected", END)

    return builder.compile(checkpointer=checkpointer)


def _open_checkpointer(db_path: Path) -> tuple[sqlite3.Connection, SqliteSaver]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    saver = SqliteSaver(conn)
    saver.setup()
    return conn, saver


def run_verified_workflow(
    csv_path: str | Path = DEFAULT_CSV_PATH,
    report_date: str | None = None,
    recipients: list[str] | None = None,
    provider: str | None = None,
    scrape_live: bool = False,
    thread_id: str | None = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> tuple[str, dict[str, Any]]:
    """Execute a brand-new verified LangGraph run and persist it in SQLite."""
    from datetime import date as dt_date

    tid = thread_id or f"run-{uuid.uuid4().hex[:10]}"
    conn, saver = _open_checkpointer(db_path)
    try:
        graph = build_workflow_graph(saver)
        config = {"configurable": {"thread_id": tid}}
        initial_state: WorkflowState = {
            "csv_path": str(csv_path),
            "scrape_live": scrape_live,
            "report_date": report_date or dt_date.today().isoformat(),
            "provider": provider,
        }
        if recipients is not None:
            initial_state["recipients"] = recipients
        result = graph.invoke(initial_state, config=config)
        return tid, result
    finally:
        conn.close()


def get_workflow_state(thread_id: str, db_path: Path = DEFAULT_DB_PATH) -> dict[str, Any] | None:
    """Inspect persisted LangGraph state for a given thread_id."""
    if not db_path.exists():
        return None
    conn, saver = _open_checkpointer(db_path)
    try:
        graph = build_workflow_graph(saver)
        snap = graph.get_state({"configurable": {"thread_id": thread_id}})
        return dict(snap.values) if snap and snap.values else None
    finally:
        conn.close()
