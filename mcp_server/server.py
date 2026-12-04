"""Real MCP Server (stdio) exposing append_to_doc and create_email_draft tools."""

from __future__ import annotations

import base64
import json
import os
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv
from mcp.server import MCPServer

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DELIVERABLES_DIR = PROJECT_ROOT / "deliverables"

mcp = MCPServer("groww-pulse-mcp")


def _append_notion_blocks(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Append entry to a Notion page if NOTION_API_KEY and NOTION_PAGE_ID are configured."""
    token = os.getenv("NOTION_API_KEY", "").strip()
    page_id = os.getenv("NOTION_PAGE_ID", "").strip()
    if not token or not page_id:
        return None

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Notion-Version": "2022-06-28",
    }
    children = [
        {
            "object": "block",
            "type": "heading_2",
            "heading_2": {
                "rich_text": [
                    {"type": "text", "text": {"content": f"Weekly Product Pulse — {payload['date']}"}}
                ]
            },
        },
        {
            "object": "block",
            "type": "paragraph",
            "paragraph": {
                "rich_text": [
                    {
                        "type": "text",
                        "text": {"content": f"Identified Fee Issue: {payload['identified_fee_issue']}"},
                    }
                ]
            },
        },
        {
            "object": "block",
            "type": "paragraph",
            "paragraph": {
                "rich_text": [{"type": "text", "text": {"content": payload["weekly_pulse"][:1900]}}]
            },
        },
    ]
    for bullet in payload["explanation_bullets"]:
        children.append(
            {
                "object": "block",
                "type": "bulleted_list_item",
                "bulleted_list_item": {
                    "rich_text": [{"type": "text", "text": {"content": bullet[:1900]}}]
                },
            }
        )
    for link in payload["source_links"]:
        children.append(
            {
                "object": "block",
                "type": "paragraph",
                "paragraph": {
                    "rich_text": [{"type": "text", "text": {"content": link, "link": {"url": link}}}]
                },
            }
        )

    resp = requests.patch(
        f"https://api.notion.com/v1/blocks/{page_id}/children",
        headers=headers,
        json={"children": children},
        timeout=20,
    )
    resp.raise_for_status()
    return {"target": "notion", "page_id": page_id, "status": "appended"}


def _create_gmail_draft(subject: str, body: str, recipients: list[str] | None = None) -> dict[str, Any] | None:
    """Create an unsent Gmail draft via Gmail REST API if GMAIL_ACCESS_TOKEN is configured."""
    token = os.getenv("GMAIL_ACCESS_TOKEN", "").strip()
    if not token:
        return None

    to_header = ", ".join(recipients) if recipients else os.getenv("SUPPORT_EMAIL_TO", "product-support@example.com")
    msg = EmailMessage()
    msg["To"] = to_header
    msg["Subject"] = subject
    msg.set_content(body)
    raw_b64 = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")

    resp = requests.post(
        "https://gmail.googleapis.com/gmail/v1/users/me/drafts",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        json={"message": {"raw": raw_b64}},
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json()
    return {"target": "gmail_api", "draft_id": data.get("id"), "to": to_header, "status": "draft_created_not_sent"}


@mcp.tool()
def append_to_doc(
    date: str,
    top_themes: list[str],
    weekly_pulse: str,
    identified_fee_issue: str,
    explanation_bullets: list[str],
    source_links: list[str],
) -> dict[str, Any]:
    """Append structured weekly pulse + fee explainer entry to Notes/Doc (local + optional Notion)."""
    DELIVERABLES_DIR.mkdir(parents=True, exist_ok=True)
    entry = {
        "appended_at_utc": datetime.now(timezone.utc).isoformat(),
        "date": date,
        "top_themes": top_themes,
        "weekly_pulse": weekly_pulse,
        "identified_fee_issue": identified_fee_issue,
        "explanation_bullets": explanation_bullets,
        "source_links": source_links,
    }

    json_log = DELIVERABLES_DIR / "notes_doc_entries.json"
    existing: list[dict[str, Any]] = []
    if json_log.exists():
        existing = json.loads(json_log.read_text(encoding="utf-8"))
    existing.append(entry)
    json_log.write_text(json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8")

    doc_md = DELIVERABLES_DIR / "notes_doc.md"
    if not doc_md.exists():
        doc_md.write_text("# Product & Support Weekly Notes Log\n\n", encoding="utf-8")

    snippet = "\n".join(
        [
            f"## Entry: {date}",
            f"- **Top Themes:** {'; '.join(top_themes)}",
            f"- **Identified Fee Issue:** {identified_fee_issue}",
            "",
            "### Weekly Product Pulse",
            weekly_pulse,
            "",
            "### Customer Fee Clarification Bullets",
            *[f"- {b}" for b in explanation_bullets],
            "",
            "**Official Sources:**",
            *[f"- {link}" for link in source_links],
            "",
            "---",
            "",
        ]
    )
    with doc_md.open("a", encoding="utf-8") as handle:
        handle.write(snippet)

    notion_result = _append_notion_blocks(entry)
    return {
        "status": "appended",
        "local_doc_path": str(doc_md),
        "local_json_path": str(json_log),
        "entry_count": len(existing),
        "remote_sync": notion_result or {"target": "local_markdown_doc", "status": "appended"},
    }


@mcp.tool()
def create_email_draft(
    subject: str,
    body: str,
    recipients: list[str] | None = None,
) -> dict[str, Any]:
    """Create an unsent Email Draft (local .eml + Markdown/JSON + optional Gmail Draft API). Never sends."""
    DELIVERABLES_DIR.mkdir(parents=True, exist_ok=True)
    created_at = datetime.now(timezone.utc).isoformat()
    draft_id = f"draft-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
    target_recipients = recipients or [os.getenv("SUPPORT_EMAIL_TO", "product-support-team@groww-pulse.local")]
    to_header = ", ".join(target_recipients)

    msg = EmailMessage()
    msg["To"] = to_header
    msg["Subject"] = subject
    msg["X-Draft-Status"] = "DRAFT-ONLY-NOT-SENT"
    msg.set_content(body)

    eml_path = DELIVERABLES_DIR / "email_draft_latest.eml"
    eml_path.write_text(msg.as_string(), encoding="utf-8")

    draft_md = DELIVERABLES_DIR / "email_draft.md"
    draft_md.write_text(
        f"# Email Draft (Not Sent)\n\n"
        f"- **Draft ID:** `{draft_id}`\n"
        f"- **Status:** `DRAFT ONLY (Auto-send disabled)`\n"
        f"- **To (Mailing List):** {to_header}\n"
        f"- **Subject:** {subject}\n\n"
        f"---\n\n{body}\n",
        encoding="utf-8",
    )

    drafts_json = DELIVERABLES_DIR / "email_drafts.json"
    existing: list[dict[str, Any]] = []
    if drafts_json.exists():
        existing = json.loads(drafts_json.read_text(encoding="utf-8"))
    existing.append(
        {
            "draft_id": draft_id,
            "created_at_utc": created_at,
            "status": "DRAFT_NOT_SENT",
            "recipients": target_recipients,
            "subject": subject,
            "body": body,
        }
    )
    drafts_json.write_text(json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8")

    gmail_result = _create_gmail_draft(subject, body, target_recipients)
    return {
        "status": "draft_created",
        "auto_sent": False,
        "draft_id": draft_id,
        "recipients": target_recipients,
        "eml_path": str(eml_path),
        "markdown_path": str(draft_md),
        "remote_sync": gmail_result or {"target": "local_eml_draft", "status": "draft_created_not_sent"},
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
