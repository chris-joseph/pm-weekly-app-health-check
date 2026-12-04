"""Programmatic validators enforcing rubric rules and hard max-3 mailing list cap."""

from __future__ import annotations

import re

from src.models import FeeExplainer, ReviewIntelligenceResult, WeeklyProductPulse

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
MAX_EMAIL_RECIPIENTS = 3


def count_words(text: str) -> int:
    """Count whitespace-delimited words in markdown/plain text."""
    return len(re.findall(r"\S+", text))


def parse_mailing_list(raw_text: str) -> list[str]:
    """Parse comma/semicolon/newline-separated email addresses, deduplicated in order."""
    tokens = re.split(r"[,;\n\r]+", raw_text or "")
    seen: set[str] = set()
    cleaned: list[str] = []
    for tok in tokens:
        addr = tok.strip()
        if addr and addr.lower() not in seen:
            seen.add(addr.lower())
            cleaned.append(addr)
    return cleaned


def validate_mailing_list(
    recipients: list[str],
    max_recipients: int = MAX_EMAIL_RECIPIENTS,
) -> list[str]:
    """Validate 1..3 valid email addresses (hard cap: max 3 emails per send)."""
    errors: list[str] = []
    if not recipients:
        errors.append("Mailing list is empty; provide 1 to 3 recipient email addresses.")
        return errors
    if len(recipients) > max_recipients:
        errors.append(
            f"Hard rule violated: max {max_recipients} recipients allowed per email (received {len(recipients)})."
        )
    for addr in recipients:
        if not EMAIL_REGEX.match(addr):
            errors.append(f"Invalid email address in mailing list: '{addr}'")
    return errors


def validate_intelligence(result: ReviewIntelligenceResult) -> list[str]:
    """Validate Step 1 output constraints."""
    errors: list[str] = []
    if not (1 <= len(result.themes) <= 5):
        errors.append(f"Expected 1..5 themes, got {len(result.themes)}")
    if not (1 <= len(result.top_3_themes) <= 3):
        errors.append(f"Expected 1..3 top themes, got {len(result.top_3_themes)}")
    if len(result.extracted_quotes) != 3:
        errors.append(f"Expected 3 user quotes, got {len(result.extracted_quotes)}")
    if not result.identified_fee_issue.issue_title.strip():
        errors.append("Missing identified fee issue title")
    return errors


def validate_pulse(pulse: WeeklyProductPulse) -> list[str]:
    """Validate Step 2 Weekly Product Pulse constraints (<=250 words, 3 actions)."""
    errors: list[str] = []
    words = count_words(pulse.markdown)
    if words > 250:
        errors.append(f"Weekly pulse exceeds 250 words ({words} words)")
    if len(pulse.action_ideas) != 3:
        errors.append(f"Expected exactly 3 action ideas, got {len(pulse.action_ideas)}")
    if not pulse.supporting_quotes:
        errors.append("Weekly pulse missing supporting quotes")
    return errors


def validate_explainer(explainer: FeeExplainer) -> list[str]:
    """Validate Step 3 Fee Explainer constraints (<=6 bullets, 2 official links, Last checked)."""
    errors: list[str] = []
    if not (1 <= len(explainer.bullets) <= 6):
        errors.append(f"Expected 1..6 bullets, got {len(explainer.bullets)}")
    if len(explainer.source_links) != 2:
        errors.append(f"Expected 2 official source links, got {len(explainer.source_links)}")
    for link in explainer.source_links:
        if not link.startswith("https://"):
            errors.append(f"Invalid official source link: {link}")
    if f"Last checked: {explainer.last_checked}" not in explainer.markdown:
        errors.append("Missing 'Last checked: YYYY-MM-DD' line in fee explainer markdown")
    return errors
