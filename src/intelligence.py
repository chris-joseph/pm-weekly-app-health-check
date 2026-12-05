"""Step 1: Review Intelligence Layer (clustering, top themes, verified quotes, fee signal)."""

from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from datetime import datetime, timedelta

from src.llm_client import LLMConfig, chat_json, resolve_llm_config
from src.models import (
    CurrentWeekSnapshot,
    FeeBreakdownItem,
    FeeIssue,
    ReviewIntelligenceResult,
    ReviewSampleItem,
    ThemeCluster,
    UserQuote,
    WeeklyTrendPoint,
)

THEME_SPECS: list[dict[str, Any]] = [
    {
        "theme_id": "app_reliability_execution",
        "name": "App Reliability, Glitches & Order Execution",
        "description": "Reports of app lag, freezing, login/OTP errors, chart issues, or delayed order execution.",
        "pattern": re.compile(
            r"\b(glitch|hang|hanging|lag|lagging|crash|slow|freeze|stuck|bug|login|otp|error|"
            r"not working|server|loading|chart|candle|execute|execution|stop ?loss|stoploss|intraday|f&o|option)\b",
            re.I,
        ),
    },
    {
        "theme_id": "fees_brokerage_charges",
        "name": "Fees, Brokerage & Unexpected Charges",
        "description": "Confusion or dissatisfaction around brokerage levels, DP/CDSL charges, AMC expectations, and post-trade deductions.",
        "pattern": re.compile(
            r"\b(charge|charges|fee|fees|brokerage|brockrage|brokrage|commission|hidden|"
            r"deduct|deducted|dp charge|dp charges|cdsl|amc|gst|stt|stamp duty|exit load|"
            r"negative balance|costly|expensive)\b",
            re.I,
        ),
    },
    {
        "theme_id": "support_trust",
        "name": "Customer Support & Platform Trust",
        "description": "Frustration with slow customer care, automated chatbot replies, unresolved tickets, and safety/trust concerns.",
        "pattern": re.compile(
            r"\b(support|customer care|customer service|ticket|response|reply|ai bot|chatbot|"
            r"agent|helpline|fraud|scam|cheat|chor|safe|safety|trust|incident|court)\b",
            re.I,
        ),
    },
    {
        "theme_id": "payments_mf_ops",
        "name": "Transfers, Withdrawals, Mandates & MF Operations",
        "description": "Issues or feature requests around deposits, withdrawals, UPI/autopay mandates, KYC, SIPs, and mutual fund SOA/Demat/NAV display.",
        "pattern": re.compile(
            r"\b(withdraw|withdrawal|deposit|add money|bank|upi|autopay|mandate|kyc|"
            r"mutual fund|mutual funds|sip|elss|swp|stp|soa|demat|folio|nav|nominee|refund|transfer)\b",
            re.I,
        ),
    },
    {
        "theme_id": "positive_ux_advocacy",
        "name": "Clean UI & Beginner Investing Experience",
        "description": "Positive feedback highlighting Groww's clean interface, ease of use for beginners, and simple SIP/investing flows.",
        "pattern": re.compile(
            r"\b(best|good|great|nice|awesome|excellent|superb|love|easy|smooth|simple|"
            r"user friendly|helpful|amazing|beginner|fantastic|trusted)\b",
            re.I,
        ),
    },
]

CONFUSION_SIGNAL_RE = re.compile(
    r"\b(don'?t understand|why|confus\w*|hidden|unexpected|unnecessary|deduct\w*|without consent|"
    r"negative balance|contract note|dp charge\w*|cdsl|exit load|stamp duty|lock.?in|soa|swp|scam|cheat\w*)\b",
    re.I,
)

FEE_SUBSIGNALS: list[dict[str, Any]] = [
    {
        "fee_category": "dp_and_hidden_post_trade_charges",
        "issue_title": "Unexpected DP (CDSL) & Post-Trade Deductions vs. 'Free/Zero AMC' Expectations",
        "pattern": re.compile(
            r"\b(dp charge|dp charges|cdsl|depository|hidden|contract note|negative balance|"
            r"unnecessary amount|extra charge|extra fee|deducted)\b",
            re.I,
        ),
    },
    {
        "fee_category": "mtf_and_api_subscription_charges",
        "issue_title": "MTF Interest, Margin Warnings & API Auto-Renewal Charges",
        "pattern": re.compile(
            r"\b(mtf|margin|square.?off|api.*charg\w*|subscription|auto.?renew\w*|interest)\b",
            re.I,
        ),
    },
    {
        "fee_category": "brokerage_and_small_order_fees",
        "issue_title": "Brokerage Fee Impact on Small Orders & F&O Trades",
        "pattern": re.compile(r"\b(brokerage|brockrage|brokrage|commission|costly|expensive)\b", re.I),
    },
    {
        "fee_category": "mf_exit_load_stamp_duty_soa",
        "issue_title": "Mutual Fund Demat vs. SOA, Stamp Duty & Exit Load / Lock-In Confusion",
        "pattern": re.compile(
            r"\b(exit load|stamp duty|lock.?in|elss|soa|swp)\b",
            re.I,
        ),
    },
]


def load_reviews_csv(csv_path: str | Path) -> list[dict[str, Any]]:
    """Load and normalize review records from CSV."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Reviews CSV not found: {path}")

    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for idx, row in enumerate(reader):
            text = " ".join((row.get("review_text") or "").split())
            if not text:
                continue
            try:
                rating = int(float(row.get("rating") or 3))
            except ValueError:
                rating = 3
            try:
                thumbs_up = int(float(row.get("thumbs_up") or 0))
            except ValueError:
                thumbs_up = 0
            records.append(
                {
                    "review_id": str(row.get("review_id") or f"row-{idx}"),
                    "date": str(row.get("date") or "")[:19],
                    "rating": max(1, min(5, rating)),
                    "thumbs_up": thumbs_up,
                    "source": str(row.get("source") or "public_csv"),
                    "review_text": text,
                }
            )
    if not records:
        raise ValueError(f"No valid reviews found in {path}")
    return records


POSITIVE_FEE_PRAISE_RE = re.compile(
    r"\b(no|zero|without|ni|free)\s+(hidden|extra|amc|annual|maintenance|account\s+opening)?\s*(charge|charges|fee|fees|commission|brokerage|amc)\b",
    re.I,
)


def _assign_themes_hybrid(records: list[dict[str, Any]]) -> list[str]:
    """Assign each review to one of <=5 themes using keyword scoring + TF-IDF centroid fallback."""
    texts = [r["review_text"] for r in records]
    vectorizer = TfidfVectorizer(stop_words="english", max_features=2000, ngram_range=(1, 2))
    tfidf = vectorizer.fit_transform(texts)

    assignments: list[str | None] = [None] * len(records)
    for idx, rec in enumerate(records):
        text = rec["review_text"]
        rating = rec["rating"]
        scores: dict[str, int] = {}
        for spec in THEME_SPECS:
            matches = spec["pattern"].findall(text)
            if matches:
                scores[spec["theme_id"]] = len(matches)

        # Prioritize specific operational/fee pain themes over generic praise when rating <= 3
        if rating <= 3:
            pain_scores = {k: v for k, v in scores.items() if k != "positive_ux_advocacy"}
            if pain_scores:
                assignments[idx] = max(pain_scores, key=pain_scores.get)  # type: ignore[arg-type]
                continue
        else:
            # For 4-5* reviews, keep fee mentions only if critical/comparative (not 'no hidden charges' praise)
            if scores.get("fees_brokerage_charges", 0) >= 2 and not POSITIVE_FEE_PRAISE_RE.search(text):
                assignments[idx] = "fees_brokerage_charges"
                continue
            if "positive_ux_advocacy" in scores or POSITIVE_FEE_PRAISE_RE.search(text):
                assignments[idx] = "positive_ux_advocacy"
                continue
            if scores:
                assignments[idx] = max(scores, key=scores.get)  # type: ignore[arg-type]
                continue

    # TF-IDF centroid fallback for any unassigned reviews
    centroids: dict[str, np.ndarray] = {}
    for spec in THEME_SPECS:
        tid = spec["theme_id"]
        member_indices = [i for i, a in enumerate(assignments) if a == tid]
        if member_indices:
            centroids[tid] = np.asarray(tfidf[member_indices].mean(axis=0))

    for idx, assigned in enumerate(assignments):
        if assigned is not None:
            continue
        if not centroids:
            assignments[idx] = THEME_SPECS[-1]["theme_id"]
            continue
        row_vec = tfidf[idx]
        best_tid = max(
            centroids,
            key=lambda tid: float(cosine_similarity(row_vec, centroids[tid])[0][0]),
        )
        # Keep 5* unassigned reviews in positive advocacy if similarity is weak
        if records[idx]["rating"] >= 4 and float(cosine_similarity(row_vec, centroids[best_tid])[0][0]) < 0.08:
            assignments[idx] = "positive_ux_advocacy"
        else:
            assignments[idx] = best_tid

    return [a or "positive_ux_advocacy" for a in assignments]


def _top_keywords_for_indices(texts: list[str], indices: list[int], top_k: int = 5) -> list[str]:
    """Extract top TF-IDF terms for a theme cluster."""
    if not indices:
        return []
    subset = [texts[i] for i in indices]
    vec = TfidfVectorizer(stop_words="english", max_features=300, ngram_range=(1, 2))
    mat = vec.fit_transform(subset)
    scores = np.asarray(mat.mean(axis=0)).ravel()
    terms = vec.get_feature_names_out()
    ranked = sorted(zip(terms, scores), key=lambda x: x[1], reverse=True)
    cleaned: list[str] = []
    for term, _ in ranked:
        if len(term) < 3 or term in {"app", "groww", "good", "best", "use"}:
            continue
        cleaned.append(term)
        if len(cleaned) >= top_k:
            break
    return cleaned


def _pick_informative_quotes(
    records: list[dict[str, Any]],
    assignments: list[str],
    top_theme_ids: list[str],
    fee_pattern: re.Pattern[str],
    count: int = 3,
) -> list[UserQuote]:
    """Pick 3 verbatim, high-signal quotes balancing top themes and the fee signal."""
    spec_map = {s["theme_id"]: s["name"] for s in THEME_SPECS}
    candidates: list[tuple[float, int, str]] = []

    for idx, rec in enumerate(records):
        text = rec["review_text"]
        words = text.split()
        if not (10 <= len(words) <= 55):
            continue
        ascii_alpha = sum(1 for ch in text if ch.isascii() and ch.isalpha())
        if ascii_alpha / max(1, len(text)) < 0.65:
            continue

        tid = assignments[idx]
        score = 0.0
        if tid in top_theme_ids:
            score += 3.0
        if fee_pattern.search(text):
            score += 2.5
        if tid != "positive_ux_advocacy" and rec["rating"] <= 2:
            score += 1.5
        if tid == "positive_ux_advocacy" and rec["rating"] >= 4:
            score += 1.5
        score += min(5.0, rec["thumbs_up"] * 0.5)
        score += min(2.0, len(words) / 20.0)
        candidates.append((score, idx, tid))

    candidates.sort(key=lambda item: item[0], reverse=True)

    picked: list[UserQuote] = []
    used_ids: set[str] = set()

    def _add_candidate(predicate) -> bool:
        for _, idx, tid in candidates:
            rec = records[idx]
            if rec["review_id"] in used_ids:
                continue
            if predicate(rec, tid):
                picked.append(
                    UserQuote(
                        review_id=rec["review_id"],
                        date=rec["date"],
                        rating=rec["rating"],
                        theme=spec_map.get(tid, tid),
                        quote=rec["review_text"],
                    )
                )
                used_ids.add(rec["review_id"])
                return True
        return False

    # Slot 1: Direct fee/charge confusion quote
    _add_candidate(lambda r, tid: bool(fee_pattern.search(r["review_text"])) and r["rating"] <= 3)
    # Slot 2: Top pain theme from top_theme_ids (non-positive, distinct from fee)
    pain_top = [t for t in top_theme_ids if t != "positive_ux_advocacy"]
    if pain_top:
        _add_candidate(lambda r, tid: tid in pain_top and r["rating"] <= 2)
    # Slot 3: Top theme #1 / advocacy balance (if in top_theme_ids) or next top theme
    if "positive_ux_advocacy" in top_theme_ids:
        _add_candidate(lambda r, tid: tid == "positive_ux_advocacy" and r["rating"] >= 4)

    while len(picked) < count:
        if not _add_candidate(lambda r, tid: True):
            break

    return picked[:count]


def _detect_fee_issue(records: list[dict[str, Any]], assignments: list[str]) -> FeeIssue:
    """Detect the primary recurring fee/charge confusion dynamically from the reviews CSV."""
    fee_records = [
        (idx, rec)
        for idx, rec in enumerate(records)
        if (THEME_SPECS[1]["pattern"].search(rec["review_text"]) or CONFUSION_SIGNAL_RE.search(rec["review_text"]))
        and not POSITIVE_FEE_PRAISE_RE.search(rec["review_text"])
    ]

    subsignal_stats: list[tuple[int, int, int, dict[str, Any], list[dict[str, Any]]]] = []
    for sub in FEE_SUBSIGNALS:
        matched = [rec for _, rec in fee_records if sub["pattern"].search(rec["review_text"])]
        neg_matched = [r for r in matched if r["rating"] <= 3]
        confused_matched = [r for r in neg_matched if CONFUSION_SIGNAL_RE.search(r["review_text"])]
        subsignal_stats.append((len(confused_matched), len(neg_matched), len(matched), sub, matched))

    subsignal_stats.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
    _, neg_count, total_count, top_sub, matched_recs = subsignal_stats[0]

    # Build a data-driven summary from actual matched reviews when LLM is offline
    matched_texts = [r["review_text"] for r in matched_recs]
    top_terms = _top_keywords_for_indices(matched_texts, list(range(len(matched_texts))), top_k=5) if matched_texts else []
    avg_fee_rating = round(sum(r["rating"] for r in matched_recs) / max(1, len(matched_recs)), 2)
    dynamic_summary = (
        f"{neg_count} of {total_count} matching reviews (avg {avg_fee_rating}★) surface confusion around "
        f"{top_sub['issue_title'].lower()}"
        + (f", frequently citing terms such as {', '.join(top_terms)}." if top_terms else ".")
    )

    supporting: list[UserQuote] = []
    for rec in sorted(
        matched_recs,
        key=lambda r: (
            len(top_sub["pattern"].findall(r["review_text"])),
            1 if CONFUSION_SIGNAL_RE.search(r["review_text"]) else 0,
            1 if r["rating"] <= 3 else 0,
            r["thumbs_up"],
            len(r["review_text"]),
        ),
        reverse=True,
    ):
        words = rec["review_text"].split()
        if 8 <= len(words) <= 60:
            supporting.append(
                UserQuote(
                    review_id=rec["review_id"],
                    date=rec["date"],
                    rating=rec["rating"],
                    theme="Fees, Brokerage & Unexpected Charges",
                    quote=rec["review_text"],
                )
            )
        if len(supporting) >= 3:
            break

    return FeeIssue(
        issue_title=top_sub["issue_title"],
        fee_category=top_sub["fee_category"],
        summary=dynamic_summary,
        mention_count=total_count,
        negative_mention_count=neg_count,
        supporting_quotes=supporting,
    )


def _refine_with_llm(
    result: ReviewIntelligenceResult,
    records: list[dict[str, Any]],
    llm_config: LLMConfig,
) -> ReviewIntelligenceResult:
    """Optionally enrich theme descriptions & fee-issue synthesis via LLM while preserving verified quotes/counts."""
    sample_fee_quotes = [q.quote for q in result.identified_fee_issue.supporting_quotes]
    cw_fee_dump = result.current_week.identified_fee_issue.model_dump() if result.current_week else None
    cw_fee_quotes = [q.quote for q in result.current_week.identified_fee_issue.supporting_quotes] if result.current_week else []
    system_prompt = (
        "You are a senior Product Analyst analyzing real customer reviews for Groww (Indian investing & Mutual Fund/ELSS app). "
        "Return strict JSON only. Do not invent numbers or quotes."
    )
    user_prompt = json.dumps(
        {
            "task": "Refine theme descriptions and summarize the recurring fee confusion cleanly based ONLY on the observed clusters and quotes.",
            "top_3_themes": [t.model_dump() for t in result.top_3_themes],
            "detected_fee_issue": result.identified_fee_issue.model_dump(),
            "sample_fee_quotes": sample_fee_quotes,
            "current_week_fee_issue": cw_fee_dump,
            "current_week_fee_quotes": cw_fee_quotes,
            "required_json_schema": {
                "theme_descriptions": {"<theme_id>": "1 concise sentence"},
                "fee_issue_title": "concise title (<=12 words)",
                "fee_issue_summary": "2 concise factual sentences grounded in the quotes",
                "current_week_fee_title": "concise title for current week fee signal (<=12 words)",
                "current_week_fee_summary": "2 concise factual sentences grounded in current_week_fee_quotes",
            },
        },
        ensure_ascii=False,
    )
    try:
        parsed = chat_json(system_prompt, user_prompt, llm_config)
        desc_map = parsed.get("theme_descriptions") or {}
        theme_lists = [result.themes, result.top_3_themes]
        if result.current_week is not None:
            theme_lists.extend([result.current_week.themes, result.current_week.top_3_themes])
        for theme_list in theme_lists:
            for theme in theme_list:
                if theme.theme_id in desc_map and isinstance(desc_map[theme.theme_id], str):
                    theme.description = desc_map[theme.theme_id].strip()
        if parsed.get("fee_issue_title"):
            result.identified_fee_issue.issue_title = str(parsed["fee_issue_title"]).strip()
        if parsed.get("fee_issue_summary"):
            result.identified_fee_issue.summary = str(parsed["fee_issue_summary"]).strip()
        if result.current_week is not None:
            if parsed.get("current_week_fee_title"):
                result.current_week.identified_fee_issue.issue_title = str(parsed["current_week_fee_title"]).strip()
            if parsed.get("current_week_fee_summary"):
                result.current_week.identified_fee_issue.summary = str(parsed["current_week_fee_summary"]).strip()
        result.mode = f"llm+deterministic ({llm_config.provider}:{llm_config.model})"
    except Exception:
        # Keep deterministic result intact if LLM call fails
        pass
    return result


def _compute_weekly_trends(records: list[dict[str, Any]]) -> list[WeeklyTrendPoint]:
    """Aggregate weekly review volume, average rating, Happy (4-5*) vs Sad (1-2*) sentiment, and fee mentions."""
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    fee_rx = THEME_SPECS[1]["pattern"]
    for rec in records:
        dt_str = (rec.get("date") or "")[:10]
        if not dt_str:
            continue
        try:
            dt = datetime.strptime(dt_str, "%Y-%m-%d")
            year, week, _ = dt.isocalendar()
            label = f"{year}-W{week:02d}"
        except ValueError:
            continue
        buckets[label].append(rec)

    points: list[WeeklyTrendPoint] = []
    for label in sorted(buckets):
        items = buckets[label]
        total_w = len(items)
        ratings = [r["rating"] for r in items]
        happy_cnt = sum(1 for r in ratings if r >= 4)
        sad_cnt = sum(1 for r in ratings if r <= 2)
        neutral_cnt = sum(1 for r in ratings if r == 3)
        points.append(
            WeeklyTrendPoint(
                week_label=label,
                review_count=total_w,
                avg_rating=round(sum(ratings) / total_w, 2),
                happy_count=happy_cnt,
                sad_count=sad_cnt,
                neutral_count=neutral_cnt,
                happy_pct=round((happy_cnt / total_w) * 100, 1),
                sad_pct=round((sad_cnt / total_w) * 100, 1),
                negative_count=sad_cnt,
                fee_mentions=sum(1 for r in items if fee_rx.search(r["review_text"])),
            )
        )
    return points


def _compute_fee_breakdown(records: list[dict[str, Any]]) -> list[FeeBreakdownItem]:
    """Break down fee/charge mentions across all FEE_SUBSIGNALS categories."""
    labels = {
        "dp_and_hidden_post_trade_charges": "DP / Post-Trade & Hidden Deductions",
        "brokerage_and_small_order_fees": "Brokerage & Small-Order Fees",
        "mf_exit_load_stamp_duty_soa": "MF / ELSS / Exit Load / SOA",
    }
    items: list[FeeBreakdownItem] = []
    for sub in FEE_SUBSIGNALS:
        matched = [r for r in records if sub["pattern"].search(r["review_text"])]
        items.append(
            FeeBreakdownItem(
                category=sub["fee_category"],
                label=labels.get(sub["fee_category"], sub["fee_category"]),
                total_mentions=len(matched),
                negative_mentions=sum(1 for r in matched if r["rating"] <= 3),
            )
        )
    items.sort(key=lambda x: x.total_mentions, reverse=True)
    return items


def _sentiment_stats(records: list[dict[str, Any]]) -> tuple[int, int, int, float, float, float]:
    """Return (happy_4_5, sad_1_2, neutral_3, happy_pct, sad_pct, avg_rating) for a slice."""
    total = len(records)
    if total == 0:
        return 0, 0, 0, 0.0, 0.0, 0.0
    ratings = [r["rating"] for r in records]
    happy = sum(1 for r in ratings if r >= 4)
    sad = sum(1 for r in ratings if r <= 2)
    neutral = sum(1 for r in ratings if r == 3)
    return (
        happy,
        sad,
        neutral,
        round((happy / total) * 100, 1),
        round((sad / total) * 100, 1),
        round(sum(ratings) / total, 2),
    )


def _build_slice_summary(
    slice_records: list[dict[str, Any]],
    slice_assignments: list[str],
    quote_count: int = 3,
) -> tuple[list[ThemeCluster], list[ThemeCluster], list[UserQuote], FeeIssue]:
    """Compute clustered themes, top 3 themes, verified verbatim quotes, and dominant fee issue for any slice."""
    texts = [r["review_text"] for r in slice_records]
    grouped: dict[str, list[int]] = defaultdict(list)
    for idx, tid in enumerate(slice_assignments):
        grouped[tid].append(idx)

    total = len(slice_records)
    spec_by_id = {s["theme_id"]: s for s in THEME_SPECS}
    clusters: list[ThemeCluster] = []
    for tid, indices in grouped.items():
        ratings = [slice_records[i]["rating"] for i in indices]
        neg_cnt = sum(1 for r in ratings if r <= 2)
        spec = spec_by_id[tid]
        clusters.append(
            ThemeCluster(
                theme_id=tid,
                name=spec["name"],
                description=spec["description"],
                review_count=len(indices),
                share_pct=round((len(indices) / total) * 100, 1),
                avg_rating=round(sum(ratings) / len(ratings), 2),
                negative_count=neg_cnt,
                top_keywords=_top_keywords_for_indices(texts, indices, top_k=5),
            )
        )

    clusters.sort(key=lambda c: c.review_count, reverse=True)
    clusters = clusters[:5]
    top_3 = clusters[:3]
    top_theme_ids = [t.theme_id for t in top_3]

    quotes = _pick_informative_quotes(
        records=slice_records,
        assignments=slice_assignments,
        top_theme_ids=top_theme_ids,
        fee_pattern=THEME_SPECS[1]["pattern"],
        count=min(quote_count, len(slice_records)),
    )
    raw_text_set = set(texts)
    for q in quotes:
        if q.quote not in raw_text_set:
            raise AssertionError(f"Extracted quote failed verbatim CSV verification: {q.review_id}")

    fee_issue = _detect_fee_issue(slice_records, slice_assignments)
    return clusters, top_3, quotes, fee_issue


def _parse_record_date(rec: dict[str, Any]) -> datetime | None:
    dt_str = (rec.get("date") or "")[:10]
    if not dt_str:
        return None
    try:
        return datetime.strptime(dt_str, "%Y-%m-%d")
    except ValueError:
        return None


def _build_current_week_snapshot(
    records: list[dict[str, Any]],
    assignments: list[str],
) -> CurrentWeekSnapshot:
    """Slice the latest 7-day window (with tiny-dataset fallback) and compute WoW sentiment deltas."""
    parsed_dates = [_parse_record_date(r) for r in records]
    valid_dates = [dt for dt in parsed_dates if dt is not None]

    prior_records: list[dict[str, Any]] = []
    if valid_dates:
        max_dt = max(valid_dates)
        cutoff_dt = max_dt - timedelta(days=6)
        prior_start = cutoff_dt - timedelta(days=7)
        prior_end = cutoff_dt - timedelta(days=1)

        curr_indices = [i for i, dt in enumerate(parsed_dates) if dt is not None and cutoff_dt <= dt <= max_dt]
        prior_indices = [i for i, dt in enumerate(parsed_dates) if dt is not None and prior_start <= dt <= prior_end]

        # Sparse/sample CSV fallback: use latest min(N, 25) reviews if <15 reviews fell in the 7-day calendar window
        if len(curr_indices) < 15 and len(records) > len(curr_indices):
            sorted_idx = sorted(range(len(records)), key=lambda i: records[i].get("date") or "", reverse=True)
            curr_indices = sorted_idx[: min(len(records), 25)]
            prior_indices = []
            curr_dates = sorted((records[i].get("date") or "")[:10] for i in curr_indices if records[i].get("date"))
            start_str = curr_dates[0] if curr_dates else ""
            end_str = curr_dates[-1] if curr_dates else ""
        else:
            start_str = cutoff_dt.strftime("%Y-%m-%d")
            end_str = max_dt.strftime("%Y-%m-%d")
        prior_records = [records[i] for i in prior_indices]
    else:
        curr_indices = list(range(min(len(records), 25)))
        start_str = ""
        end_str = ""

    curr_records = [records[i] for i in curr_indices]
    curr_assignments = [assignments[i] for i in curr_indices]

    cw_clusters, cw_top_3, cw_quotes, cw_fee_issue = _build_slice_summary(
        curr_records, curr_assignments, quote_count=3
    )
    happy_cnt, sad_cnt, neutral_cnt, happy_pct, sad_pct, avg_rating = _sentiment_stats(curr_records)

    if prior_records:
        _, _, _, p_happy_pct, p_sad_pct, p_avg = _sentiment_stats(prior_records)
        wow_vol = len(curr_records) - len(prior_records)
        wow_rating = round(avg_rating - p_avg, 2)
        wow_happy_pct = round(happy_pct - p_happy_pct, 1)
        wow_sad_pct = round(sad_pct - p_sad_pct, 1)
    else:
        wow_vol = 0
        wow_rating = 0.0
        wow_happy_pct = 0.0
        wow_sad_pct = 0.0

    return CurrentWeekSnapshot(
        start_date=start_str,
        end_date=end_str,
        total_reviews=len(curr_records),
        avg_rating=avg_rating,
        happy_count=happy_cnt,
        sad_count=sad_cnt,
        neutral_count=neutral_cnt,
        happy_pct=happy_pct,
        sad_pct=sad_pct,
        wow_volume_delta=wow_vol,
        wow_rating_delta=wow_rating,
        wow_happy_pct_delta=wow_happy_pct,
        wow_sad_pct_delta=wow_sad_pct,
        themes=cw_clusters,
        top_3_themes=cw_top_3,
        extracted_quotes=cw_quotes,
        identified_fee_issue=cw_fee_issue,
    )


def analyze_reviews(
    csv_path: str | Path,
    provider: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
) -> ReviewIntelligenceResult:
    """Run Step 1 Review Intelligence Layer on a public reviews CSV."""
    records = load_reviews_csv(csv_path)
    assignments = _assign_themes_hybrid(records)
    total = len(records)
    spec_by_id = {s["theme_id"]: s for s in THEME_SPECS}

    clusters, top_3, quotes, fee_issue = _build_slice_summary(records, assignments, quote_count=3)
    current_week = _build_current_week_snapshot(records, assignments)
    weekly_trends = _compute_weekly_trends(records)
    fee_breakdown = _compute_fee_breakdown(records)

    rating_dist = {str(star): 0 for star in range(1, 6)}
    for r in records:
        rating_dist[str(r["rating"])] = rating_dist.get(str(r["rating"]), 0) + 1

    fee_rx = THEME_SPECS[1]["pattern"]
    recent_reviews: list[ReviewSampleItem] = []
    sorted_indices = sorted(range(len(records)), key=lambda i: records[i]["date"], reverse=True)
    for idx in sorted_indices[:80]:
        rec = records[idx]
        tid = assignments[idx]
        recent_reviews.append(
            ReviewSampleItem(
                review_id=rec["review_id"],
                date=rec["date"],
                rating=rec["rating"],
                theme=spec_by_id[tid]["name"],
                is_fee_related=bool(fee_rx.search(rec["review_text"])),
                review_text=rec["review_text"],
            )
        )

    dates = sorted(r["date"] for r in records if r["date"])
    avg_rating = round(sum(r["rating"] for r in records) / total, 2)
    result = ReviewIntelligenceResult(
        dataset_path=str(csv_path),
        total_reviews=total,
        avg_rating=avg_rating,
        date_range_start=dates[0][:10] if dates else "",
        date_range_end=dates[-1][:10] if dates else "",
        mode="deterministic",
        themes=clusters,
        top_3_themes=top_3,
        extracted_quotes=quotes,
        identified_fee_issue=fee_issue,
        weekly_trends=weekly_trends,
        rating_distribution=rating_dist,
        fee_breakdown=fee_breakdown,
        recent_reviews=recent_reviews,
        current_week=current_week,
    )

    llm_cfg = resolve_llm_config(provider_override=provider, api_key_override=api_key, model_override=model)
    if llm_cfg is not None:
        result = _refine_with_llm(result, records, llm_cfg)

    return result


if __name__ == "__main__":
    default_csv = Path(__file__).resolve().parent.parent / "data" / "groww_reviews_8_12_weeks.csv"
    output = analyze_reviews(default_csv)
    print(json.dumps(output.model_dump(), indent=2, ensure_ascii=False))
