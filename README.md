# Groww & Groww Mutual Fund ELSS — Modern Agentic Product Pulse Dashboard

Companion workflow to Milestone 4 ([elssragbot.zanfort.com](https://elssragbot.zanfort.com)) built with **FastAPI + Modern HTML/CSS/Chart.js Dashboard + LangGraph + Official MCP + Resend**, ready for single-container Coolify deployment on a Hostinger VPS.

---

## Pipeline & Architecture

Every time the dashboard loads (or **New Run** is clicked), a fresh LangGraph run executes:

```text
1. Collecting Data      (data/groww_reviews_8_12_weeks.csv or live Play Store scrape)
   └─► 2. Synthesize Reviews     (≤5 themes, top 3, 3 CSV-verified quotes, fee issue, weekly trends)
        └─► 3. Build Dashboard   (Pulse ≤250w, Fee Explainer ≤6 bullets, KPI Impacts, Wins/Issues)
             └─► 4. Verifier Agent (Policy + LLM alignment + max-3 mailing list check)
                  └─► 5. MCP Tools (append_to_doc + create_email_draft)
                       └─► Optional Manual Click: Send Email via Resend (max 3 recipients)
```

---

## What Fee Issue Was Identified from Reviews?

Across **3,044 real Google Play Store reviews** (`com.nextbillion.groww`, spanning **`2026-09-16` to `2026-12-03`**):
- **Identified Fee Issue:** **Unexpected DP and Post-Trade Charges Confuse Users** (`31` direct DP/hidden/post-trade deduction mentions, `27` negative ≤3★; within `241` total fee/brokerage mentions).
- **Derived Support Explanation:** Explains ₹0 AMC / ₹0 Direct MF commission vs. Equity DP sell charges (`₹3.50` male / `₹3.25` female depository + `₹16.50` Groww + `18% GST`), statutory levies (including `0.005%` MF purchase stamp duty), and Groww ELSS Tax Saver Fund's `Nil` exit load & 3-year lock-in using [`https://groww.in/pricing`](https://groww.in/pricing) and [`https://groww.in/help/mutual-funds/order/what-is-exit-load--71`](https://groww.in/help/mutual-funds/order/what-is-exit-load--71).

---

## Where MCP Approval & Email Rules Happen

1. **Autonomous Verifier Agent ([`src/verifier_agent.py`](src/verifier_agent.py) & [`src/graph.py`](src/graph.py)):** Audits Step 1–3 constraints (`≤250` words, `≤6` bullets, `2` official links, `Last checked:` stamp, verbatim quotes), neutral tone, mailing list validity, and LLM semantic alignment before routing to MCP execution.
2. **Hard Code Gate ([`src/mcp_client.py`](src/mcp_client.py)):** `execute_approved_mcp_actions(..., approved)` raises `PermissionError` unless `approved is True` and logs every decision to `deliverables/mcp_approval_audit.jsonl`.
3. **Resend Mailing Service Hard Rule ([`src/mailer.py`](src/mailer.py) & [`src/validators.py`](src/validators.py)):** Enforces **max 3 recipients per email send** across the UI, FastAPI `/api/send-email` endpoint, Verifier Agent, and `send_email_via_resend()`.

---

## How to Run Locally

```bash
cd /home/chris/Project/groww_feedback_pulse
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # Add OPENROUTER_API_KEY / GROQ_API_KEY and RESEND_API_KEY

# Launch the FastAPI + HTML/CSS/Chart.js Dashboard
uvicorn server:app --host 0.0.0.0 --port 8000
```

Open **`http://localhost:8000`** — a new pipeline run starts automatically on load.

### Run Automated Tests
```bash
pytest -v
```

---

## Deploy on Hostinger VPS (Coolify)

Two supported options in Coolify:

### Option A — Dockerfile Build Pack (Recommended)
1. **New Resource → Public/Private Git Repository** pointing to this repo.
2. **Build Pack:** `Dockerfile` | **Exposed Port:** `8000`.
3. **Healthcheck:** Path `/api/health` (also baked into [`Dockerfile`](Dockerfile)).
4. **Persistent Storage:** Add volumes mounted at `/app/data` and `/app/deliverables`.
5. **Environment Variables:** Set `OPENROUTER_API_KEY` or `GROQ_API_KEY` (or `DEEPSEEK_API_KEY`), `RESEND_API_KEY`, `RESEND_FROM_EMAIL`, and optional `NOTION_API_KEY` / `NOTION_PAGE_ID` / `GMAIL_ACCESS_TOKEN`.
6. **Domain:** Attach your subdomain (e.g., `pulse.zanfort.com`) — `uvicorn` is configured with `--proxy-headers --forwarded-allow-ips='*'` for Coolify's Traefik reverse proxy.

### Option B — Docker Compose Build Pack
1. Select **Docker Compose** in Coolify using [`docker-compose.yml`](docker-compose.yml).
2. Configure the same environment variables in Coolify; named volumes (`pulse_data`, `pulse_deliverables`) automatically preserve CSVs, SQLite checkpoints, and deliverables across redeploys.

---

## Deliverables Index

| Deliverable | File Path |
| :--- | :--- |
| **Dashboard & Backend** | [`server.py`](server.py) & [`static/`](static/) (`index.html`, `styles.css`, `app.js`) |
| **LangGraph + Agents** | [`src/graph.py`](src/graph.py), [`src/intelligence.py`](src/intelligence.py), [`src/dashboard_synthesizer.py`](src/dashboard_synthesizer.py), [`src/verifier_agent.py`](src/verifier_agent.py) |
| **MCP Server & Mailer** | [`mcp_server/server.py`](mcp_server/server.py), [`src/mcp_client.py`](src/mcp_client.py), [`src/mailer.py`](src/mailer.py) |
| **Weekly Product Pulse** | [`deliverables/weekly_product_pulse.md`](deliverables/weekly_product_pulse.md) |
| **Fee Explainer** | [`deliverables/fee_explainer.md`](deliverables/fee_explainer.md) |
| **Notes/Doc Appended Entry** | [`deliverables/notes_doc.md`](deliverables/notes_doc.md) & [`deliverables/notes_doc_entries.json`](deliverables/notes_doc_entries.json) |
| **Email Draft (Unsent)** | [`deliverables/email_draft.md`](deliverables/email_draft.md) & [`deliverables/email_draft_latest.eml`](deliverables/email_draft_latest.eml) |
| **Reviews CSV Sample** | [`data/reviews_sample.csv`](data/reviews_sample.csv) (Full dataset: [`data/groww_reviews_8_12_weeks.csv`](data/groww_reviews_8_12_weeks.csv)) |
| **Source List (6 URLs)** | [`deliverables/sources.md`](deliverables/sources.md) |

