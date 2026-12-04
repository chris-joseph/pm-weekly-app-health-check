"""Unit tests for Step 1 Review Intelligence Layer."""

from pathlib import Path

from src.intelligence import analyze_reviews, load_reviews_csv

DATA_SAMPLE = Path(__file__).resolve().parent.parent / "data" / "reviews_sample.csv"


def test_intelligence_constraints_on_sample_csv() -> None:
    records = load_reviews_csv(DATA_SAMPLE)
    raw_texts = {r["review_text"] for r in records}

    result = analyze_reviews(DATA_SAMPLE, provider="none")

    assert 1 <= len(result.themes) <= 5
    assert 1 <= len(result.top_3_themes) <= 3
    assert len(result.extracted_quotes) == 3
    for q in result.extracted_quotes:
        assert q.quote in raw_texts

    assert result.identified_fee_issue.issue_title
    assert result.identified_fee_issue.mention_count >= 1
    assert sum(t.review_count for t in result.themes) == result.total_reviews
