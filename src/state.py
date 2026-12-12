import operator
from typing import Annotated, Any, Optional, TypedDict


class ScoutState(TypedDict):
    user_id: str
    role: str
    location: str
    seniority: Optional[str]
    work_mode: Optional[str]
    currency: str
    require_plan_approval: bool
    clarification_needed: bool
    clarification_questions: list[str]
    clarification_answers: list[str]
    search_plan: Optional[dict[str, Any]]
    raw_postings: list[dict[str, Any]]
    deduped_postings: list[dict[str, Any]]
    retry_count: int
    min_postings_threshold: int
    batch_analyses: Annotated[list[dict[str, Any]], operator.add]
    brief: Optional[dict[str, Any]]
    brief_markdown: Optional[str]
    error_log: Annotated[list[str], operator.add]
    data_sources: Annotated[list[str], operator.add]
