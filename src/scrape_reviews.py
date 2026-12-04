"""Fetch public Google Play Store reviews for Groww (last 8-12 weeks)."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from google_play_scraper import Sort, reviews

APP_ID = "com.nextbillion.groww"
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data"

CSV_FIELDNAMES = [
    "review_id",
    "date",
    "rating",
    "thumbs_up",
    "app_version",
    "source",
    "review_text",
]


def normalize_text(text: str | None) -> str:
    """Collapse internal newlines and excessive whitespace for clean CSV rows."""
    if not text:
        return ""
    return " ".join(text.split())


def fetch_recent_reviews(
    app_id: str = APP_ID,
    weeks: int = 12,
    max_fetch: int = 3000,
    min_words: int = 4,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Fetch newest Google Play reviews within the last `weeks` weeks."""
    all_rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    continuation_token = None
    cutoff_date: datetime | None = None
    latest_date: datetime | None = None
    oldest_seen: datetime | None = None
    reached_cutoff = False
    batches = 0

    while len(all_rows) < max_fetch and not reached_cutoff:
        batch_size = min(200, max_fetch - len(all_rows))
        result, continuation_token = reviews(
            app_id,
            lang="en",
            country="in",
            sort=Sort.NEWEST,
            count=batch_size,
            continuation_token=continuation_token,
        )
        batches += 1
        if not result:
            break

        for item in result:
            review_id = str(item.get("reviewId", "")).strip()
            if not review_id or review_id in seen_ids:
                continue
            seen_ids.add(review_id)

            at_dt = item.get("at")
            if not isinstance(at_dt, datetime):
                continue
            if at_dt.tzinfo is None:
                at_dt = at_dt.replace(tzinfo=timezone.utc)

            if latest_date is None:
                latest_date = at_dt
                cutoff_date = latest_date - timedelta(weeks=weeks)

            oldest_seen = at_dt if oldest_seen is None else min(oldest_seen, at_dt)

            if cutoff_date is not None and at_dt < cutoff_date:
                reached_cutoff = True
                continue

            cleaned_text = normalize_text(item.get("content"))
            if len(cleaned_text.split()) < min_words:
                continue

            all_rows.append(
                {
                    "review_id": review_id,
                    "date": at_dt.strftime("%Y-%m-%d %H:%M:%S"),
                    "rating": item.get("score", ""),
                    "thumbs_up": item.get("thumbsUpCount", 0),
                    "app_version": item.get("reviewCreatedVersion") or "",
                    "source": f"google_play:{app_id}",
                    "review_text": cleaned_text,
                }
            )

        if continuation_token is None:
            break

    stats = {
        "batches": batches,
        "latest_date": latest_date.isoformat() if latest_date else None,
        "cutoff_date": cutoff_date.isoformat() if cutoff_date else None,
        "oldest_seen": oldest_seen.isoformat() if oldest_seen else None,
        "reached_cutoff": reached_cutoff,
        "kept_rows": len(all_rows),
    }
    return all_rows, stats


def write_csv(rows: list[dict[str, Any]], path: Path) -> None:
    """Write normalized review records to CSV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Scrape Groww Play Store reviews.")
    parser.add_argument("--weeks", type=int, default=12, help="Lookback window in weeks (8-12 recommended).")
    parser.add_argument("--max-fetch", type=int, default=3000, help="Max reviews to inspect.")
    parser.add_argument("--min-words", type=int, default=4, help="Minimum words per review to keep.")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_DIR / "groww_reviews_8_12_weeks.csv",
        help="Output CSV path.",
    )
    args = parser.parse_args()

    rows, stats = fetch_recent_reviews(
        weeks=args.weeks,
        max_fetch=args.max_fetch,
        min_words=args.min_words,
    )
    write_csv(rows, args.output)
    print(f"Saved {len(rows)} reviews to {args.output}")
    for key, value in stats.items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
