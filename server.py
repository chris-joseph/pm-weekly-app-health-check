"""FastAPI Backend serving the Modern HTML/CSS/JS Dashboard, LangGraph Runs & Resend Mailer."""

from __future__ import annotations

import os
import tempfile
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.graph import get_workflow_state, run_verified_workflow
from src.llm_client import get_configured_providers, resolve_llm_config
from src.mailer import render_email_html, send_email_via_resend
from src.rate_limiter import (
    DEFAULT_EMAIL_RATE_LIMIT_DB,
    EMAIL_WINDOW_SECONDS,
    MAX_EMAIL_SENDS_PER_WINDOW,
    RateLimitStatus,
    SlidingWindowRateLimiter,
)
from src.validators import MAX_EMAIL_RECIPIENTS, parse_mailing_list, validate_mailing_list

PROJECT_ROOT = Path(__file__).resolve().parent
STATIC_DIR = PROJECT_ROOT / "static"
FULL_CSV = PROJECT_ROOT / "data" / "groww_reviews_8_12_weeks.csv"
SAMPLE_CSV = PROJECT_ROOT / "data" / "reviews_sample.csv"

rate_limiter = SlidingWindowRateLimiter()
email_rate_limiter = SlidingWindowRateLimiter(
    db_path=DEFAULT_EMAIL_RATE_LIMIT_DB,
    max_requests=MAX_EMAIL_SENDS_PER_WINDOW,
    window_seconds=EMAIL_WINDOW_SECONDS,
)

app = FastAPI(
    title="Groww Product Pulse & Agent-Verified MCP Dashboard",
    version="2.0.0",
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.middleware("http")
async def add_cache_headers(request: Request, call_next):
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


class StartRunRequest(BaseModel):
    dataset: str = "full"  # "full" or "sample"
    scrape_live: bool = False
    provider: str = "auto"
    report_date: str | None = None
    recipients: list[str] = Field(
        default_factory=lambda: [
            "product-team@groww-pulse.local",
            "support-ops@groww-pulse.local",
        ]
    )


class SendEmailRequest(BaseModel):
    recipients_raw: str = ""
    recipients: list[str] | None = None
    subject: str
    text_body: str
    pulse_markdown: str = ""
    explainer_markdown: str = ""


def _extract_client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "default"


def _enforce_rate_limit(
    limiter: SlidingWindowRateLimiter,
    request: Request,
    action_label: str,
    window_label: str,
    include_latest_thread: bool = False,
) -> tuple[str, RateLimitStatus]:
    client_key = _extract_client_key(request)
    status = limiter.consume(client_key)
    if not status.allowed:
        mins, secs = divmod(status.retry_after_seconds, 60)
        wait_str = f"{mins}m {secs}s" if mins else f"{secs}s"
        detail: dict[str, Any] = {
            "message": (
                f"Rate limit reached: max {status.limit} {action_label} per {window_label}. "
                f"Try again in {wait_str}."
            ),
            "retry_after_seconds": status.retry_after_seconds,
            "rate_limit": asdict(status),
        }
        if include_latest_thread:
            detail["latest_thread_id"] = limiter.latest_thread_id()
        raise HTTPException(
            status_code=429,
            detail=detail,
            headers={"Retry-After": str(status.retry_after_seconds)},
        )
    return client_key, status


@app.get("/")
def serve_dashboard() -> FileResponse:
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Dashboard frontend not found.")
    return FileResponse(index_file)


@app.get("/api/health")
def healthcheck(request: Request) -> dict[str, Any]:
    client_key = _extract_client_key(request)
    llm_cfg = resolve_llm_config()
    rl_status = rate_limiter.peek(client_key)
    email_rl_status = email_rate_limiter.peek(client_key)
    return {
        "status": "ok",
        "llm_active": llm_cfg is not None,
        "llm_provider": llm_cfg.provider if llm_cfg else "deterministic",
        "llm_model": llm_cfg.model if llm_cfg else None,
        "configured_llm_providers": get_configured_providers(),
        "resend_configured": bool(os.getenv("RESEND_API_KEY", "").strip()),
        "notion_configured": bool(
            os.getenv("NOTION_API_KEY", "").strip() and os.getenv("NOTION_PAGE_ID", "").strip()
        ),
        "gmail_configured": bool(os.getenv("GMAIL_ACCESS_TOKEN", "").strip()),
        "max_email_recipients": MAX_EMAIL_RECIPIENTS,
        "rate_limit": asdict(rl_status),
        "email_rate_limit": asdict(email_rl_status),
        "latest_thread_id": rate_limiter.latest_thread_id(),
    }


@app.post("/api/runs/start")
def api_start_run(req: StartRunRequest, request: Request) -> dict[str, Any]:
    client_key, rl_status = _enforce_rate_limit(
        rate_limiter, request, "refreshes", "15 minutes", include_latest_thread=True
    )
    csv_path = SAMPLE_CSV if req.dataset == "sample" else FULL_CSV
    provider_arg = None if req.provider == "auto" else req.provider
    recipients = req.recipients or ["product-team@groww-pulse.local", "support-ops@groww-pulse.local"]

    tid, state = run_verified_workflow(
        csv_path=csv_path,
        report_date=req.report_date or date.today().isoformat(),
        recipients=recipients,
        provider=provider_arg,
        scrape_live=req.scrape_live,
    )
    rate_limiter.set_latest_thread_id(client_key, tid)
    return {"thread_id": tid, "rate_limit": asdict(rl_status), **state}


@app.post("/api/runs/upload")
async def api_upload_and_run(
    request: Request,
    file: UploadFile = File(...),
    provider: str = Form("auto"),
    recipients_raw: str = Form("product-team@groww-pulse.local, support-ops@groww-pulse.local"),
) -> dict[str, Any]:
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Please upload a valid .csv file.")

    client_key, rl_status = _enforce_rate_limit(
        rate_limiter, request, "refreshes", "15 minutes", include_latest_thread=True
    )
    content = await file.read()
    tmp_csv = Path(tempfile.gettempdir()) / "groww_uploaded_reviews.csv"
    tmp_csv.write_bytes(content)

    recipients = parse_mailing_list(recipients_raw)
    provider_arg = None if provider == "auto" else provider

    tid, state = run_verified_workflow(
        csv_path=tmp_csv,
        report_date=date.today().isoformat(),
        recipients=recipients,
        provider=provider_arg,
        scrape_live=False,
    )
    rate_limiter.set_latest_thread_id(client_key, tid)
    return {"thread_id": tid, "rate_limit": asdict(rl_status), **state}


@app.get("/api/runs/latest")
def api_get_latest_run(request: Request) -> dict[str, Any]:
    tid = rate_limiter.latest_thread_id()
    if not tid:
        raise HTTPException(status_code=404, detail="No persisted runs found yet.")
    state = get_workflow_state(tid)
    if state is None:
        raise HTTPException(status_code=404, detail=f"Latest thread '{tid}' not found.")
    rl_status = rate_limiter.peek(_extract_client_key(request))
    return {"thread_id": tid, "rate_limit": asdict(rl_status), **state}


@app.get("/api/runs/{thread_id}")
def api_get_run(thread_id: str) -> dict[str, Any]:
    state = get_workflow_state(thread_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"Thread '{thread_id}' not found.")
    return {"thread_id": thread_id, **state}


@app.post("/api/send-email")
def api_send_email(req: SendEmailRequest, request: Request) -> JSONResponse:
    recipients = (
        req.recipients
        if req.recipients is not None
        else parse_mailing_list(req.recipients_raw)
    )
    errors = validate_mailing_list(recipients, max_recipients=MAX_EMAIL_RECIPIENTS)
    if errors:
        raise HTTPException(status_code=422, detail=" ".join(errors))

    _, email_rl_status = _enforce_rate_limit(
        email_rate_limiter, request, "email sends", "30 minutes", include_latest_thread=False
    )

    html_body = render_email_html(
        subject=req.subject,
        pulse_markdown=req.pulse_markdown or req.text_body,
        explainer_markdown=req.explainer_markdown or "",
        recipients=recipients,
    )
    try:
        res = send_email_via_resend(
            recipients=recipients,
            subject=req.subject,
            text_body=req.text_body,
            html_body=html_body,
        )
        return JSONResponse(
            status_code=200,
            content={**res, "email_rate_limit": asdict(email_rl_status)},
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
