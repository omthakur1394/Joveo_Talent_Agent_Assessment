from typing import Literal, Optional
from pydantic import BaseModel, Field


class ClarificationAssessment(BaseModel):
    is_clear: bool = Field(description="True only if both role and location are specific enough to search.")
    reason: str = Field(description="Brief explanation of why the request is clear or ambiguous.")
    questions: list[str] = Field(
        default_factory=list,
        description="1 to 3 targeted clarifying questions if ambiguous; empty if clear.",
    )


class SearchPlan(BaseModel):
    role_variants: list[str] = Field(
        description="1 to 4 job title search variants to query."
    )
    location: str = Field(description="Normalized city, state, or region to search.")
    country_code: str = Field(
        default="us",
        description="Two-letter country code for Adzuna (e.g. us, in, gb, ca, au, de).",
    )
    date_range_days: int = Field(
        default=30,
        description="Lookback window in days (e.g. 30, 60, 90).",
    )
    target_postings: int = Field(
        default=40,
        description="Target number of postings to collect.",
    )
    notes: str = Field(default="", description="Brief rationale for the search plan.")


class JobPosting(BaseModel):
    id: str
    title: str
    company: str = "Unknown"
    location: str = "Unknown"
    created: Optional[str] = None
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    salary_is_predicted: bool = False
    salary_currency: str = "USD"
    salary_period: str = "annual"
    description: str = ""
    redirect_url: Optional[str] = None
    source: str = "adzuna"


class BatchExtraction(BaseModel):
    skill_mentions: dict[str, int] = Field(
        default_factory=dict,
        description="Canonical skill name mapped to number of postings in this batch mentioning it.",
    )
    relevant_posting_ids: list[str] = Field(
        default_factory=list,
        description="IDs of postings in this batch that are genuinely relevant to the target role.",
    )
    notable_patterns: list[str] = Field(
        default_factory=list,
        description="Short factual observations from this batch.",
    )


class BatchAnalysis(BaseModel):
    batch_index: int
    posting_count: int
    relevant_count: int
    recent_7d_count: int
    employer_counts: dict[str, int] = Field(default_factory=dict)
    annual_salaries: list[float] = Field(default_factory=list)
    disclosed_pay_count: int = 0
    skill_counts: dict[str, int] = Field(default_factory=dict)
    notable_patterns: list[str] = Field(default_factory=list)


class Insight(BaseModel):
    title: str
    detail: str
    confidence: Literal["High", "Medium", "Low"]
    posting_count: int


class Recommendations(BaseModel):
    suggested_title: str
    salary_band: str
    top_skills: list[str] = Field(description="Top 5 to 8 skills to lead the job description with.")


class DemandStats(BaseModel):
    total_postings_analysed: int
    recent_7d_postings: int
    top_employers: list[str]


class CompensationStats(BaseModel):
    currency: str
    period: str
    disclosed_share_pct: float
    disclosed_count: int
    median_salary: Optional[float] = None
    p25_salary: Optional[float] = None
    p75_salary: Optional[float] = None


class SkillStat(BaseModel):
    skill: str
    count: int
    share_pct: float


class RunNotes(BaseModel):
    questions_asked: list[str] = Field(default_factory=list)
    answers_given: list[str] = Field(default_factory=list)
    postings_analysed: int
    retries_used: int
    data_sources: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


class MarketBrief(BaseModel):
    role: str
    location: str
    summary: str = Field(description="2 to 3 sentences on the market for this role and location.")
    insights: list[Insight]
    recommendations: Recommendations
    hiring_outlook: Literal["Favourable", "Competitive", "Hard to fill"]
    outlook_reason: str = Field(description="One-line reason for the hiring outlook.")
    demand_stats: DemandStats
    compensation_stats: CompensationStats
    top_skills: list[SkillStat]
    run_notes: RunNotes
