"""Typed Pydantic schemas for the Groww Feedback -> Dashboard -> MCP -> Resend workflow."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ThemeCluster(BaseModel):
    theme_id: str
    name: str
    description: str
    review_count: int
    share_pct: float
    avg_rating: float
    negative_count: int
    top_keywords: list[str] = Field(default_factory=list)


class UserQuote(BaseModel):
    review_id: str
    date: str
    rating: int
    theme: str
    quote: str


class FeeIssue(BaseModel):
    issue_title: str
    fee_category: str
    summary: str
    mention_count: int
    negative_mention_count: int
    supporting_quotes: list[UserQuote] = Field(default_factory=list)


class WeeklyTrendPoint(BaseModel):
    week_label: str
    review_count: int
    avg_rating: float
    happy_count: int = 0
    sad_count: int = 0
    neutral_count: int = 0
    happy_pct: float = 0.0
    sad_pct: float = 0.0
    negative_count: int
    fee_mentions: int


class FeeBreakdownItem(BaseModel):
    category: str
    label: str
    total_mentions: int
    negative_mentions: int


class ReviewSampleItem(BaseModel):
    review_id: str
    date: str
    rating: int
    theme: str
    is_fee_related: bool
    review_text: str


class CurrentWeekSnapshot(BaseModel):
    start_date: str
    end_date: str
    total_reviews: int
    avg_rating: float
    happy_count: int
    sad_count: int
    neutral_count: int
    happy_pct: float
    sad_pct: float
    wow_volume_delta: int = 0
    wow_rating_delta: float = 0.0
    wow_happy_pct_delta: float = 0.0
    wow_sad_pct_delta: float = 0.0
    themes: list[ThemeCluster] = Field(..., max_length=5)
    top_3_themes: list[ThemeCluster] = Field(..., min_length=1, max_length=3)
    extracted_quotes: list[UserQuote] = Field(..., min_length=1, max_length=3)
    identified_fee_issue: FeeIssue


class ReviewIntelligenceResult(BaseModel):
    dataset_path: str
    total_reviews: int
    avg_rating: float
    date_range_start: str
    date_range_end: str
    mode: str
    themes: list[ThemeCluster] = Field(..., max_length=5)
    top_3_themes: list[ThemeCluster] = Field(..., min_length=1, max_length=3)
    extracted_quotes: list[UserQuote] = Field(..., min_length=3, max_length=3)
    identified_fee_issue: FeeIssue
    current_week: CurrentWeekSnapshot | None = None
    weekly_trends: list[WeeklyTrendPoint] = Field(default_factory=list)
    rating_distribution: dict[str, int] = Field(default_factory=dict)
    fee_breakdown: list[FeeBreakdownItem] = Field(default_factory=list)
    recent_reviews: list[ReviewSampleItem] = Field(default_factory=list)


class WeeklyProductPulse(BaseModel):
    date: str
    word_count: int
    markdown: str
    top_themes_summary: list[str]
    supporting_quotes: list[UserQuote]
    key_observation: str
    action_ideas: list[str] = Field(..., min_length=3, max_length=3)


class FeeExplainer(BaseModel):
    identified_fee_issue: str
    bullets: list[str] = Field(..., min_length=1, max_length=6)
    source_links: list[str] = Field(..., min_length=2, max_length=2)
    last_checked: str
    markdown: str


class KpiImpactItem(BaseModel):
    metric: str
    direction: str  # "up" or "down"
    estimated_impact: str
    affected_volume: str
    rationale: str


class IssueOrWinItem(BaseModel):
    title: str
    count: int
    avg_rating: float
    summary: str
    sample_quote: str


class ActionPriorityItem(BaseModel):
    action: str
    owner: str
    impact: str
    effort: str


class DashboardSynthesis(BaseModel):
    headline: str
    executive_summary: str
    synthesis_mode: str
    kpi_impacts: list[KpiImpactItem] = Field(default_factory=list)
    common_wins: list[IssueOrWinItem] = Field(default_factory=list)
    common_issues: list[IssueOrWinItem] = Field(default_factory=list)
    action_matrix: list[ActionPriorityItem] = Field(default_factory=list)


class DocAppendPayload(BaseModel):
    date: str
    top_themes: list[str]
    weekly_pulse: str
    identified_fee_issue: str
    explanation_bullets: list[str]
    source_links: list[str]


class EmailDraftPayload(BaseModel):
    recipients: list[str] = Field(default_factory=list)
    subject: str
    body: str


class EvalMetric(BaseModel):
    name: str
    score: float
    passed: bool
    detail: str


class EvalReport(BaseModel):
    overall_score: float
    passed: bool
    evaluated_at_utc: str
    metrics: list[EvalMetric] = Field(default_factory=list)


class VerificationCheck(BaseModel):
    name: str
    passed: bool
    detail: str


class VerificationReport(BaseModel):
    approved: bool
    verifier_mode: str
    confidence: float
    reasoning: str
    checks: list[VerificationCheck] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
