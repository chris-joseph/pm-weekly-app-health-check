"""Resend Mailing Service with strict hard rule: max 3 emails per send."""

from __future__ import annotations

import html
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

from src.validators import MAX_EMAIL_RECIPIENTS, validate_mailing_list

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SEND_AUDIT_LOG = PROJECT_ROOT / "deliverables" / "email_send_audit.jsonl"
RESEND_API_URL = "https://api.resend.com/emails"


def render_email_html(
    subject: str,
    pulse_markdown: str,
    explainer_markdown: str,
    recipients: list[str],
) -> str:
    """Render a clean, minimal HTML email template from the Weekly Pulse & Fee Explainer."""

    def _md_lines_to_html(md_text: str) -> str:
        blocks: list[str] = []
        in_list = False
        for raw_line in md_text.splitlines():
            line = raw_line.strip()
            if not line:
                if in_list:
                    blocks.append("</ul>")
                    in_list = False
                continue
            escaped = html.escape(line)
            if line.startswith("### "):
                if in_list:
                    blocks.append("</ul>")
                    in_list = False
                blocks.append(
                    f"<h3 style='margin:16px 0 8px;font-size:15px;color:#0f172a;'>{escaped[4:]}</h3>"
                )
            elif line.startswith("- "):
                if not in_list:
                    blocks.append("<ul style='margin:6px 0 12px;padding-left:20px;color:#334155;'>")
                    in_list = True
                item = escaped[2:].replace("**", "")
                blocks.append(f"<li style='margin:4px 0;line-height:1.5;'>{item}</li>")
            else:
                if in_list:
                    blocks.append("</ul>")
                    in_list = False
                cleaned = escaped.replace("**", "")
                blocks.append(f"<p style='margin:6px 0;line-height:1.55;color:#334155;'>{cleaned}</p>")
        if in_list:
            blocks.append("</ul>")
        return "\n".join(blocks)

    pulse_html = _md_lines_to_html(pulse_markdown)
    explainer_html = _md_lines_to_html(explainer_markdown)
    to_display = html.escape(", ".join(recipients))
    subj_display = html.escape(subject)

    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>{subj_display}</title></head>
<body style="margin:0;padding:28px;background:#f8fafc;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;color:#0f172a;">
  <div style="max-width:640px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;border-radius:10px;overflow:hidden;">
    <div style="padding:22px 26px;border-bottom:1px solid #e2e8f0;background:#ffffff;">
      <div style="font-size:11px;font-weight:700;color:#00875a;letter-spacing:0.06em;text-transform:uppercase;">Groww &amp; Groww Mutual Fund · Weekly Product Brief</div>
      <h2 style="margin:8px 0 6px;font-size:18px;font-weight:700;color:#0f172a;line-height:1.35;">{subj_display}</h2>
      <div style="font-size:12px;color:#64748b;">To: {to_display}</div>
    </div>
    <div style="padding:22px 26px;">
      <div style="font-size:11px;font-weight:700;color:#64748b;letter-spacing:0.05em;text-transform:uppercase;margin-bottom:8px;">Internal Product Pulse</div>
      {pulse_html}
      <hr style="border:none;border-top:1px solid #e2e8f0;margin:22px 0;" />
      <div style="font-size:11px;font-weight:700;color:#64748b;letter-spacing:0.05em;text-transform:uppercase;margin-bottom:8px;">Support Knowledge Snippet</div>
      {explainer_html}
    </div>
  </div>
</body>
</html>"""


def _log_send_event(event: dict[str, Any]) -> None:
    SEND_AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
    with SEND_AUDIT_LOG.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")


def send_email_via_resend(
    recipients: list[str],
    subject: str,
    text_body: str,
    html_body: str | None = None,
    api_key_override: str | None = None,
    from_email_override: str | None = None,
) -> dict[str, Any]:
    """Send email via Resend API with hard cap of max 3 recipients per email."""
    errors = validate_mailing_list(recipients, max_recipients=MAX_EMAIL_RECIPIENTS)
    if errors:
        raise ValueError("; ".join(errors))

    if len(recipients) > MAX_EMAIL_RECIPIENTS:
        raise ValueError(f"Hard rule violation: max {MAX_EMAIL_RECIPIENTS} emails allowed per send.")

    api_key = (api_key_override or os.getenv("RESEND_API_KEY", "")).strip()
    if not api_key:
        raise RuntimeError(
            "RESEND_API_KEY is not configured. Add RESEND_API_KEY (and optional RESEND_FROM_EMAIL) in .env."
        )

    from_email = (
        from_email_override
        or os.getenv("RESEND_FROM_EMAIL", "").strip()
        or "Groww Product Pulse <onboarding@resend.dev>"
    )

    payload: dict[str, Any] = {
        "from": from_email,
        "to": recipients,
        "subject": subject,
        "text": text_body,
    }
    if html_body:
        payload["html"] = html_body

    resp = requests.post(
        RESEND_API_URL,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=20,
    )
    if not resp.ok:
        err_msg = f"Resend API error ({resp.status_code}): {resp.text}"
        _log_send_event(
            {
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "status": "error",
                "recipients": recipients,
                "subject": subject,
                "error": err_msg,
            }
        )
        raise RuntimeError(err_msg)

    data = resp.json()
    result = {
        "status": "sent",
        "provider": "resend",
        "email_id": data.get("id"),
        "from": from_email,
        "recipients": recipients,
        "recipient_count": len(recipients),
        "max_allowed": MAX_EMAIL_RECIPIENTS,
        "subject": subject,
    }
    _log_send_event({"timestamp_utc": datetime.now(timezone.utc).isoformat(), **result})
    return result
