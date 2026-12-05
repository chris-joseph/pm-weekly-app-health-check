# Groww Voice of Customer — Weekly App Review Trend & Support Alignment

An automated **Product & Support Operations workflow** built for **Groww & Groww Mutual Fund (ELSS)** ([companion to the Milestone 4 ELSS FAQ assistant](https://elssragbot.zanfort.com)). It turns raw public app store reviews into a weekly trend pulse, surfaces recurring fee confusion, and keeps Product, Tech Support, and Engineering aligned on what users are actually experiencing.

---

## Why This Exists (The PM Use Case)

Every week, thousands of users leave reviews on the Google Play Store describing what works, what breaks, and where pricing or product flows confuse them. Manually reading 3,000+ reviews is slow, inconsistent, and rarely reaches Support or Engineering in time to deflect tickets.

This system automates the **weekly app review trend check** end-to-end:

1. **Track Weekly Sentiment & Trends:** Pulls the last 8–12 weeks of public Groww reviews (`3,000+` reviews), groups them into clear themes, and visualizes week-over-week rating shifts, wins, and friction points.
2. **Catch Recurring Customer Confusion Early:** Pinpoints the single fee or charge pattern causing the most user frustration—backed by verbatim user quotes so teams see exact customer language.
3. **Align Product, Tech Support & Leadership:**
   - **For Product & Engineering:** Generates a crisp **≤250-word Internal Product Brief** with 3 prioritized product fixes and projected KPI impact.
   - **For Tech Support & Ops:** Produces a **facts-only Support Knowledge Snippet** (≤6 bullets, grounded in official Groww/SEBI disclosures) that agents can copy directly into tickets or help macros.
   - **For Cross-Team Awareness:** Logs the weekly summary into internal notes and prepares an email brief (with one-click **Resend** dispatch, capped at 3 recipients) to notify stakeholders without spamming.

---

## What Users Are Confused About (Observed Review Insight)

Analyzing **3,044 real Google Play Store reviews** (`com.nextbillion.groww`, `2026-09-16` to `2026-12-03`):

- **Top Themes:**
  1. **Clean UI & Beginner Investing Experience** (`58.6%`, `4.74★`) — users love the clean interface and zero-AMC onboarding.
  2. **App Reliability, Glitches & Order Execution** (`17.4%`, `2.12★`) — T-PIN loading delays and market-hour lag drive negative ratings.
  3. **Customer Support & Platform Trust** (`9.1%`, `1.52★`) — disconnect between AI chatbot answers and live support escalation.
- **Primary Fee Misunderstanding:** **DP (Depository Participant) & Post-Trade Charges vs. "Zero AMC" Expectations** (`31` direct post-trade/DP/hidden deduction mentions, `27` negative `≤3★`; within `241` total fee reviews).
  - Users see *"₹0 AMC"* and *"₹0 Commission Direct Mutual Funds"* and expect zero deductions, then get surprised when **DP sell charges** (`₹3.50` male / `₹3.25` female depository + `₹16.50` Groww + `18% GST`), **statutory levies** (STT, `0.005%` MF purchase stamp duty, Exchange/SEBI fees), or **Restat-SOA/Redemption (`₹20 + GST`)** appear on contract notes.
  - The generated Support Snippet clarifies each charge neutrally using [`https://groww.in/pricing`](https://groww.in/pricing) and [`https://groww.in/help/mutual-funds/order/what-is-exit-load--71`](https://groww.in/help/mutual-funds/order/what-is-exit-load--71) (including Groww ELSS Tax Saver Fund's `Nil` exit load and 3-year statutory lock-in).

---

## How the Weekly Workflow Operates

1. **Collect Reviews:** Reads the 8–12 week CSV (or scrapes fresh Google Play reviews up to the latest date when **Sync Play Store** is enabled).
2. **Cluster & Synthesize:** Groups reviews into ≤5 themes, selects 3 CSV-verified verbatim quotes, detects the top fee confusion, and projects potential KPI impact (Rating Recovery, Ticket Deflection, Flow Conversion, FCR).
3. **Verify Before Sharing (Quality & Compliance Gate):** An autonomous Verifier Agent ([`src/verifier_agent.py`](src/verifier_agent.py)) audits word limits, official source links, quote accuracy, neutral tone, and the mailing list before allowing any external write.
4. **Sync & Stage Communication:** Records the pulse to the Notes Log and stages an unsent email draft via MCP ([`mcp_server/server.py`](mcp_server/server.py), gated by [`src/mcp_client.py`](src/mcp_client.py)). Stakeholders can send the brief directly via **Resend** ([`src/mailer.py`](src/mailer.py), hard-capped at **max 3 recipients per send**).
5. **Rate Limits & Guardrails:** Pipeline refreshes (`POST /api/runs/start` and `/api/runs/upload`) are rate-limited to **max 3 runs per 15 minutes** (falling back to the latest cached run), and email sends (`POST /api/send-email`) are rate-limited to **max 5 send requests per 30 minutes** ([`src/rate_limiter.py`](src/rate_limiter.py)).

---

## Technical Setup (Secondary Reference)

### Stack
- **Backend & UI:** FastAPI + HTML/CSS/Chart.js dashboard (`server.py`, `static/`)
- **Orchestration & Persistence:** LangGraph `StateGraph` + SQLite (`checkpoints.sqlite`, `rate_limits.sqlite`)
- **LLM Providers:** OpenRouter, Groq, DeepSeek, Gemini, or OpenAI (with automatic offline deterministic fallback if no key is set)
- **Integrations:** Official `mcp` Python SDK (`append_to_doc`, `create_email_draft`), Resend (`POST /api/send-email`), optional Notion & Gmail Drafts

### Run Locally
```bash
cd /home/chris/Project/groww_feedback_pulse
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # Optional: add OPENROUTER_API_KEY / GROQ_API_KEY and RESEND_API_KEY

uvicorn server:app --host 0.0.0.0 --port 8000
```
Open **`http://localhost:8000`** — a fresh run executes on load, showing active API key indicators and remaining refresh quota in the status bar.

### Run Automated Tests
```bash
pytest -v
```

### Deploy on Hostinger VPS (Coolify)
- **Option A — Dockerfile:** Build Pack `Dockerfile`, Port `8000`, Healthcheck `/api/health`, persistent volumes at `/app/data` and `/app/deliverables`.
- **Option B — Docker Compose:** Use [`docker-compose.yml`](docker-compose.yml) with named volumes (`pulse_data`, `pulse_deliverables`).
- Set environment variables in Coolify: `OPENROUTER_API_KEY` or `GROQ_API_KEY` (or `DEEPSEEK_API_KEY`), `RESEND_API_KEY`, `RESEND_FROM_EMAIL`, and optional `NOTION_API_KEY` / `NOTION_PAGE_ID`.

---

## Deliverables Index

| Deliverable | File Path |
| :--- | :--- |
| **Dashboard & Backend** | [`server.py`](server.py) & [`static/`](static/) (`index.html`, `styles.css`, `app.js`) |
| **Workflow, Agents & Guardrails** | [`src/graph.py`](src/graph.py), [`src/intelligence.py`](src/intelligence.py), [`src/dashboard_synthesizer.py`](src/dashboard_synthesizer.py), [`src/verifier_agent.py`](src/verifier_agent.py), [`src/rate_limiter.py`](src/rate_limiter.py) |
| **MCP Server & Resend Mailer** | [`mcp_server/server.py`](mcp_server/server.py), [`src/mcp_client.py`](src/mcp_client.py), [`src/mailer.py`](src/mailer.py) |
| **Weekly Product Pulse** | [`deliverables/weekly_product_pulse.md`](deliverables/weekly_product_pulse.md) |
| **Fee Explainer** | [`deliverables/fee_explainer.md`](deliverables/fee_explainer.md) |
| **Notes/Doc Appended Entry** | [`deliverables/notes_doc.md`](deliverables/notes_doc.md) & [`deliverables/notes_doc_entries.json`](deliverables/notes_doc_entries.json) |
| **Email Draft (Unsent)** | [`deliverables/email_draft.md`](deliverables/email_draft.md) & [`deliverables/email_draft_latest.eml`](deliverables/email_draft_latest.eml) |
| **Reviews CSV Sample** | [`data/reviews_sample.csv`](data/reviews_sample.csv) (Full dataset: [`data/groww_reviews_8_12_weeks.csv`](data/groww_reviews_8_12_weeks.csv)) |
| **Source List (6 URLs)** | [`deliverables/sources.md`](deliverables/sources.md) |
