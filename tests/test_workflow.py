"""End-to-end tests for Dashboard Synthesis, Verifier Agent, Max-3 Resend Mailer, FastAPI & MCP."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import mcp_server.server as mcp_srv
import server as server_mod
from server import app as fastapi_app
from src.dashboard_synthesizer import synthesize_dashboard
from src.generators import (
    build_doc_payload,
    build_email_draft_payload,
    generate_fee_explainer,
    generate_weekly_pulse,
)
from src.graph import get_workflow_state, run_verified_workflow
from src.intelligence import analyze_reviews
from src.mailer import render_email_html, send_email_via_resend
from src.mcp_client import execute_approved_mcp_actions
from src.rate_limiter import SlidingWindowRateLimiter
from src.validators import (
    MAX_EMAIL_RECIPIENTS,
    parse_mailing_list,
    validate_explainer,
    validate_intelligence,
    validate_mailing_list,
    validate_pulse,
)

DATA_SAMPLE = Path(__file__).resolve().parent.parent / "data" / "reviews_sample.csv"
SERVER_SCRIPT = Path(__file__).resolve().parent.parent / "mcp_server" / "server.py"
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_pulse_explainer_dashboard_and_max3_mailing_rule() -> None:
    intel = analyze_reviews(DATA_SAMPLE, provider="none")
    assert validate_intelligence(intel) == []
    assert intel.weekly_trends
    assert sum(intel.rating_distribution.values()) == intel.total_reviews

    pulse = generate_weekly_pulse(intel, report_date="2026-12-04", provider="none")
    assert validate_pulse(pulse) == []
    assert pulse.word_count <= 250

    explainer = generate_fee_explainer(intel, report_date="2026-12-04", provider="none")
    assert validate_explainer(explainer) == []

    dash = synthesize_dashboard(intel, pulse, explainer, provider="none")
    assert len(dash.kpi_impacts) >= 2
    assert len(dash.common_wins) >= 1
    assert len(dash.common_issues) >= 1
    assert len(dash.action_matrix) == 3

    parsed = parse_mailing_list("a@groww.in, b@groww.in, c@groww.in")
    assert validate_mailing_list(parsed) == []
    assert MAX_EMAIL_RECIPIENTS == 3
    four = parse_mailing_list("a@groww.in, b@groww.in, c@groww.in, d@groww.in")
    assert any("max 3" in e.lower() for e in validate_mailing_list(four))


def test_resend_mailer_hard_cap_and_mocked_send(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.mailer.SEND_AUDIT_LOG", tmp_path / "send_audit.jsonl")

    # Hard cap: 4 recipients must raise ValueError before any HTTP call
    with pytest.raises(ValueError, match="max 3"):
        send_email_via_resend(
            recipients=["a@x.com", "b@x.com", "c@x.com", "d@x.com"],
            subject="Test",
            text_body="Body",
            api_key_override="re_test_123",
        )

    class _FakeResp:
        ok = True
        status_code = 200
        text = '{"id":"email_123"}'

        def json(self):
            return {"id": "email_123"}

    captured = {}

    def _fake_post(url, headers=None, json=None, timeout=20):
        captured["url"] = url
        captured["payload"] = json
        return _FakeResp()

    monkeypatch.setattr("src.mailer.requests.post", _fake_post)

    html = render_email_html("Subj", "**Pulse**", "- Fact 1", ["pm@x.com", "sup@x.com"])
    res = send_email_via_resend(
        recipients=["pm@x.com", "sup@x.com"],
        subject="Subj",
        text_body="Text body",
        html_body=html,
        api_key_override="re_test_123",
    )
    assert res["status"] == "sent"
    assert res["email_id"] == "email_123"
    assert captured["payload"]["to"] == ["pm@x.com", "sup@x.com"]
    assert (tmp_path / "send_audit.jsonl").exists()


def test_verifier_agent_blocks_over_3_recipients(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "checkpoints.sqlite"
    monkeypatch.setattr("src.graph.DELIVERABLES_DIR", tmp_path / "deliv")
    monkeypatch.setattr("src.mcp_client.AUDIT_LOG_PATH", tmp_path / "audit.jsonl")

    tid, state = run_verified_workflow(
        csv_path=DATA_SAMPLE,
        report_date="2026-12-04",
        recipients=["a@x.com", "b@x.com", "c@x.com", "d@x.com"],
        provider="none",
        db_path=db_path,
    )
    assert state["approved"] is False
    assert state["status"] == "rejected"
    assert state["mcp_result"]["blocked"] is True
    assert get_workflow_state(tid, db_path=db_path) is not None


def test_rate_limiter_sliding_window_max_3_per_15_mins(tmp_path: Path) -> None:
    limiter = SlidingWindowRateLimiter(db_path=tmp_path / "rl.sqlite", max_requests=3, window_seconds=900)
    t0 = 1_700_000_000.0

    for i in range(3):
        st = limiter.consume("10.0.0.1", thread_id=f"run-{i}", now=t0 + i * 10)
        assert st.allowed is True
        assert st.remaining == 2 - i

    blocked = limiter.consume("10.0.0.1", now=t0 + 30)
    assert blocked.allowed is False
    assert blocked.remaining == 0
    assert blocked.retry_after_seconds == 870

    # Different client key has independent quota
    other = limiter.consume("10.0.0.2", now=t0 + 30)
    assert other.allowed is True

    # After 15 minutes + 1s from oldest event, slot frees up
    refreshed = limiter.consume("10.0.0.1", now=t0 + 901)
    assert refreshed.allowed is True


def test_fastapi_dashboard_and_send_endpoint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.graph.DEFAULT_DB_PATH", tmp_path / "checkpoints.sqlite")
    monkeypatch.setattr("src.graph.DELIVERABLES_DIR", tmp_path / "deliv")
    monkeypatch.setattr("src.mcp_client.AUDIT_LOG_PATH", tmp_path / "audit.jsonl")
    monkeypatch.setattr(
        server_mod,
        "rate_limiter",
        SlidingWindowRateLimiter(db_path=tmp_path / "rl.sqlite", max_requests=3, window_seconds=900),
    )
    monkeypatch.setattr(
        server_mod,
        "email_rate_limiter",
        SlidingWindowRateLimiter(db_path=tmp_path / "email_rl.sqlite", max_requests=5, window_seconds=1800),
    )
    monkeypatch.setattr(
        "src.mcp_client._call_mcp_tools_async",
        lambda doc_p, email_p: _fake_async_mcp(doc_p, email_p),
    )

    client = TestClient(fastapi_app)
    assert client.get("/").status_code == 200
    health = client.get("/api/health").json()
    assert health["max_email_recipients"] == 3
    assert isinstance(health["configured_llm_providers"], dict)
    assert "openrouter" in health["configured_llm_providers"]
    assert "groq" in health["configured_llm_providers"]
    assert health["rate_limit"]["limit"] == 3
    assert health["rate_limit"]["remaining"] == 3
    assert health["email_rate_limit"]["limit"] == 5
    assert health["email_rate_limit"]["remaining"] == 5

    for expected_rem in (2, 1, 0):
        start_res = client.post(
            "/api/runs/start",
            json={"dataset": "sample", "provider": "none", "recipients": ["pm@x.com", "sup@x.com"]},
        )
        assert start_res.status_code == 200
        body = start_res.json()
        assert body["status"] == "completed"
        assert body["rate_limit"]["remaining"] == expected_rem
        assert body["dashboard"]["kpi_impacts"]
        assert "<html" in body["email_html"].lower()

    # 4th refresh within 15 mins must be rejected with 429 + Retry-After
    limited = client.post(
        "/api/runs/start",
        json={"dataset": "sample", "provider": "none", "recipients": ["pm@x.com"]},
    )
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0
    assert limited.json()["detail"]["latest_thread_id"] is not None

    # /api/runs/latest still serves the most recent cached run
    latest_res = client.get("/api/runs/latest")
    assert latest_res.status_code == 200
    assert latest_res.json()["status"] == "completed"

    # Over 3 recipients rejected at API layer with 422 (and must NOT consume email quota)
    bad_send = client.post(
        "/api/send-email",
        json={
            "recipients": ["a@x.com", "b@x.com", "c@x.com", "d@x.com"],
            "subject": "Subj",
            "text_body": "Body",
        },
    )
    assert bad_send.status_code == 422

    # Mock Resend send and verify 5 sends allowed, 6th blocked with 429 + Retry-After
    monkeypatch.setattr(
        server_mod,
        "send_email_via_resend",
        lambda recipients, subject, text_body, html_body=None: {
            "status": "sent",
            "email_id": "re_ok",
            "recipients": recipients,
        },
    )
    for expected_email_rem in (4, 3, 2, 1, 0):
        ok_send = client.post(
            "/api/send-email",
            json={"recipients": ["pm@x.com"], "subject": "Subj", "text_body": "Body"},
        )
        assert ok_send.status_code == 200
        assert ok_send.json()["email_rate_limit"]["remaining"] == expected_email_rem

    sixth_send = client.post(
        "/api/send-email",
        json={"recipients": ["pm@x.com"], "subject": "Subj", "text_body": "Body"},
    )
    assert sixth_send.status_code == 429
    assert int(sixth_send.headers["Retry-After"]) > 0


async def _fake_async_mcp(doc_p, email_p):
    return {
        "available_mcp_tools": ["append_to_doc", "create_email_draft"],
        "append_to_doc": {"status": "appended", "date": doc_p.date},
        "create_email_draft": {
            "status": "draft_created",
            "auto_sent": False,
            "draft_id": "draft-test",
            "recipients": email_p.recipients,
        },
    }


def test_mcp_approval_gate_and_stdio_discovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.mcp_client.AUDIT_LOG_PATH", tmp_path / "audit.jsonl")
    intel = analyze_reviews(DATA_SAMPLE, provider="none")
    pulse = generate_weekly_pulse(intel, report_date="2026-12-04", provider="none")
    explainer = generate_fee_explainer(intel, report_date="2026-12-04", provider="none")
    with pytest.raises(PermissionError):
        execute_approved_mcp_actions(
            build_doc_payload(intel, pulse, explainer),
            build_email_draft_payload(pulse, explainer, recipients=["pm@x.com"]),
            approved=False,
        )

    async def _discover() -> list[str]:
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(SERVER_SCRIPT)],
            cwd=str(PROJECT_ROOT),
        )
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as session:
                await session.initialize()
                listed = await session.list_tools()
                return [t.name for t in listed.tools]

    tool_names = asyncio.run(_discover())
    assert "append_to_doc" in tool_names
    assert "create_email_draft" in tool_names
