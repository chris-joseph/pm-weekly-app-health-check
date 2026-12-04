"""Approval-gated MCP stdio client connecting to mcp_server/server.py."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from src.models import DocAppendPayload, EmailDraftPayload

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SERVER_SCRIPT = PROJECT_ROOT / "mcp_server" / "server.py"
AUDIT_LOG_PATH = PROJECT_ROOT / "deliverables" / "mcp_approval_audit.jsonl"


def _log_approval_decision(
    approved: bool,
    actor: str,
    doc_payload: DocAppendPayload,
    email_payload: EmailDraftPayload,
    results: dict[str, Any] | None = None,
) -> None:
    """Persist an immutable audit trail of every approval or rejection decision."""
    AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "approved": approved,
        "actor": actor,
        "tools_requested": ["append_to_doc", "create_email_draft"],
        "doc_date": doc_payload.date,
        "identified_fee_issue": doc_payload.identified_fee_issue,
        "email_recipients": email_payload.recipients,
        "email_subject": email_payload.subject,
        "results": results,
    }
    with AUDIT_LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


async def _call_mcp_tools_async(
    doc_payload: DocAppendPayload,
    email_payload: EmailDraftPayload,
) -> dict[str, Any]:
    """Connect to the local stdio MCPServer, discover tools, and execute both tools."""
    server_params = StdioServerParameters(
        command=sys.executable,
        args=[str(SERVER_SCRIPT)],
        cwd=str(PROJECT_ROOT),
    )
    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            listed = await session.list_tools()
            available_tools = [t.name for t in listed.tools]

            doc_res = await session.call_tool("append_to_doc", doc_payload.model_dump())
            email_res = await session.call_tool("create_email_draft", email_payload.model_dump())

            def _extract_text(tool_result: Any) -> Any:
                texts = [c.text for c in getattr(tool_result, "content", []) if hasattr(c, "text")]
                joined = "\n".join(texts).strip()
                try:
                    return json.loads(joined)
                except Exception:
                    return joined

            return {
                "available_mcp_tools": available_tools,
                "append_to_doc": _extract_text(doc_res),
                "create_email_draft": _extract_text(email_res),
            }


def execute_approved_mcp_actions(
    doc_payload: DocAppendPayload,
    email_payload: EmailDraftPayload,
    approved: bool,
    actor: str = "human_reviewer",
) -> dict[str, Any]:
    """Hard approval gate: refuses to call MCP tools unless approved is explicitly True."""
    if approved is not True:
        _log_approval_decision(
            approved=False,
            actor=actor,
            doc_payload=doc_payload,
            email_payload=email_payload,
            results={"blocked": True, "reason": "Explicit user approval not granted"},
        )
        raise PermissionError(
            "MCP execution blocked by approval gate: explicit user approval (approved=True) is required."
        )

    results = asyncio.run(_call_mcp_tools_async(doc_payload, email_payload))
    _log_approval_decision(
        approved=True,
        actor=actor,
        doc_payload=doc_payload,
        email_payload=email_payload,
        results=results,
    )
    return results
