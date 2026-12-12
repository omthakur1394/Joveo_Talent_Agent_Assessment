import json
import os
import re
import statistics
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_groq import ChatGroq
from langgraph.store.base import BaseStore
from langgraph.types import interrupt
from src.formatter import brief_to_markdown
from src.schemas import (
    BatchExtraction,
    ClarificationAssessment,
    MarketBrief,
    SearchPlan,
)
from src.state import ScoutState
from src.tools import COUNTRY_CURRENCY_MAP, search_jobs_api

SKILL_ALIASES = {
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "psql": "PostgreSQL",
    "js": "JavaScript",
    "javascript": "JavaScript",
    "ts": "TypeScript",
    "typescript": "TypeScript",
    "py": "Python",
    "python": "Python",
    "k8s": "Kubernetes",
    "kubernetes": "Kubernetes",
    "aws": "AWS",
    "amazon web services": "AWS",
    "gcp": "GCP",
    "google cloud": "GCP",
    "google cloud platform": "GCP",
    "powerbi": "Power BI",
    "power bi": "Power BI",
    "ms excel": "Excel",
    "microsoft excel": "Excel",
    "excel": "Excel",
    "sql": "SQL",
    "tableau": "Tableau",
    "spark": "Apache Spark",
    "apache spark": "Apache Spark",
    "react": "React",
    "reactjs": "React",
    "react.js": "React",
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
    "ci/cd": "CI/CD",
    "cicd": "CI/CD",
}


def _get_llm(model_env: str = "GROQ_MODEL", default_model: str = "openai/gpt-oss-120b") -> ChatGroq:
    model_name = os.getenv(model_env, default_model)
    return ChatGroq(model=model_name, temperature=0)


def _invoke_structured(schema: type, system_prompt: str, user_prompt: str) -> Any:
    messages = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
    primary = _get_llm("GROQ_MODEL", "openai/gpt-oss-120b")
    try:
        return primary.with_structured_output(schema).invoke(messages)
    except Exception:
        fallback = _get_llm("GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b")
        return fallback.with_structured_output(schema).invoke(messages)


def _canonical_skill(raw: str) -> str:
    cleaned = raw.strip()
    key = re.sub(r"\s+", " ", cleaned.lower())
    return SKILL_ALIASES.get(key, cleaned)


def _normalize_salary(posting: dict[str, Any]) -> float | None:
    s_min = posting.get("salary_min")
    s_max = posting.get("salary_max")
    vals = [float(v) for v in (s_min, s_max) if v is not None and float(v) > 0]
    if not vals:
        return None
    mid = sum(vals) / len(vals)
    period = (posting.get("salary_period") or "annual").lower()
    if period == "hourly" or mid < 250:
        return round(mid * 2080, 2)
    if period == "monthly" or (250 <= mid < 15000 and (posting.get("salary_currency") or "USD") == "USD"):
        return round(mid * 12, 2)
    return round(mid, 2)


def _is_recent_7d(created_str: str | None) -> bool:
    if not created_str:
        return False
    try:
        if created_str.isdigit():
            dt = datetime.fromtimestamp(int(created_str), tz=timezone.utc)
        else:
            dt = datetime.fromisoformat(created_str.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        return dt >= datetime.now(timezone.utc) - timedelta(days=7)
    except Exception:
        return False


def intake_node(state: ScoutState, store: BaseStore) -> dict[str, Any]:
    user_id = state.get("user_id") or "default_user"
    currency = (state.get("currency") or "").strip().upper()
    if not currency:
        saved = store.get(("preferences", user_id), "settings")
        if saved and isinstance(saved.value, dict):
            currency = saved.value.get("currency", "USD")
        else:
            currency = "USD"
    return {
        "user_id": user_id,
        "currency": currency,
        "retry_count": 0,
        "min_postings_threshold": state.get("min_postings_threshold") or 10,
        "raw_postings": [],
        "deduped_postings": [],
        "clarification_questions": [],
        "clarification_answers": [],
    }


def assess_clarity_node(state: ScoutState) -> dict[str, Any]:
    system_prompt = (
        "You evaluate whether a hiring request is specific enough to search job boards. "
        "A request is CLEAR if both the role discipline (e.g. 'Data Analyst', 'Backend Software Engineer', 'Registered Nurse') "
        "and a specific market/location (e.g. 'Bangalore', 'Austin, TX', 'London', 'Remote US') are identifiable. "
        "A request is AMBIGUOUS if the role is overly broad (e.g. 'Engineer', 'Manager', 'Developer', 'Analyst' without specialization) "
        "or the location is too broad/ambiguous (e.g. a huge state like 'Texas' or 'California' without knowing city vs statewide, or missing location). "
        "If ambiguous, generate 1 to 3 concise, targeted clarifying questions."
    )
    user_prompt = (
        f"Role: {state.get('role', '')}\n"
        f"Location: {state.get('location', '')}\n"
        f"Seniority: {state.get('seniority') or 'Not specified'}\n"
        f"Work mode: {state.get('work_mode') or 'Not specified'}\n"
        f"Currency: {state.get('currency') or 'USD'}"
    )
    assessment: ClarificationAssessment = _invoke_structured(
        ClarificationAssessment, system_prompt, user_prompt
    )
    questions = assessment.questions[:3] if not assessment.is_clear else []
    if not assessment.is_clear and not questions:
        questions = [
            f"Could you specify the exact specialization or discipline for '{state.get('role', 'this role')}'?",
            f"Should we target a specific city in '{state.get('location', 'this location')}' or the entire region?",
        ]
    return {
        "clarification_needed": not assessment.is_clear,
        "clarification_questions": questions,
    }


def clarify_node(state: ScoutState) -> dict[str, Any]:
    questions = state.get("clarification_questions") or []
    response = interrupt(
        {
            "type": "clarification",
            "questions": questions,
        }
    )
    if isinstance(response, dict):
        answers = response.get("answers", [])
        if isinstance(answers, str):
            answers = [answers]
    elif isinstance(response, list):
        answers = [str(a) for a in response]
    else:
        answers = [str(response)]

    cleaned_answers = [a.strip() if a and str(a).strip() else "No preference / use best judgement" for a in answers]
    return {
        "clarification_answers": cleaned_answers,
        "clarification_needed": False,
    }


def plan_search_node(state: ScoutState) -> dict[str, Any]:
    qa_pairs = []
    for q, a in zip(state.get("clarification_questions", []), state.get("clarification_answers", [])):
        qa_pairs.append(f"Q: {q}\nA: {a}")
    qa_text = "\n".join(qa_pairs) if qa_pairs else "None"

    system_prompt = (
        "Create a practical job-board search plan from the hiring request and any clarifying answers. "
        "Provide 2 to 3 realistic job title variants, normalize the location, pick the 2-letter country_code "
        "(e.g. 'in' for India/Bangalore, 'us' for US/Texas/Austin, 'gb' for UK/London, 'ca' for Canada, 'de' for Germany), "
        "set date_range_days (usually 30), and target_postings (30 to 60). "
        "If the user's clarifying answer was vague, make a sensible default assumption and note it."
    )
    user_prompt = (
        f"Role: {state.get('role', '')}\n"
        f"Location: {state.get('location', '')}\n"
        f"Seniority: {state.get('seniority') or 'Any'}\n"
        f"Work mode: {state.get('work_mode') or 'Any'}\n"
        f"Clarifications:\n{qa_text}"
    )
    plan: SearchPlan = _invoke_structured(SearchPlan, system_prompt, user_prompt)
    plan_dict = plan.model_dump()

    inferred_currency = state.get("currency") or COUNTRY_CURRENCY_MAP.get(plan.country_code.lower(), "USD")

    if state.get("require_plan_approval"):
        approval = interrupt({"type": "plan_approval", "plan": plan_dict})
        if isinstance(approval, dict) and approval.get("plan"):
            plan_dict.update(approval["plan"])

    return {
        "search_plan": plan_dict,
        "currency": inferred_currency,
    }


def fetch_postings_node(state: ScoutState) -> dict[str, Any]:
    plan = state.get("search_plan") or {}
    variants = plan.get("role_variants") or [state.get("role", "")]
    location = plan.get("location") or state.get("location", "")
    country_code = plan.get("country_code", "us")
    max_days = int(plan.get("date_range_days", 30))

    llm = _get_llm("GROQ_MODEL", "openai/gpt-oss-120b").bind_tools([search_jobs_api])
    system_prompt = (
        "You are a talent market researcher. Use the search_jobs_api tool to fetch real job postings "
        "for the given role variants and location. Call the tool for each variant (up to 3 tool calls)."
    )
    user_prompt = (
        f"Role variants: {variants}\n"
        f"Location: {location}\n"
        f"Country code: {country_code}\n"
        f"Max days old: {max_days}\n"
        f"Results per page: 25"
    )

    collected: list[dict[str, Any]] = list(state.get("raw_postings") or [])
    errors: list[str] = []
    sources: set[str] = set()

    try:
        ai_msg = llm.invoke([SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)])
        tool_calls = getattr(ai_msg, "tool_calls", None) or []
    except Exception as exc:
        tool_calls = []
        errors.append(f"Tool-calling LLM error: {exc}")

    if not tool_calls:
        for variant in variants[:2]:
            tool_calls.append(
                {
                    "name": "search_jobs_api",
                    "args": {
                        "query": variant,
                        "location": location,
                        "country_code": country_code,
                        "max_days_old": max_days,
                        "results_per_page": 25,
                        "page": 1,
                    },
                }
            )

    for tc in tool_calls:
        if tc.get("name") == "search_jobs_api":
            raw_res = search_jobs_api.invoke(tc.get("args", {}))
            try:
                parsed = json.loads(raw_res)
                collected.extend(parsed.get("postings", []))
                errors.extend(parsed.get("errors", []))
            except Exception as exc:
                errors.append(f"Tool parse error: {exc}")

    seen_keys: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for p in collected:
        norm_key = (
            re.sub(r"\W+", "", (p.get("title") or "").lower()),
            re.sub(r"\W+", "", (p.get("company") or "").lower()),
            re.sub(r"\W+", "", (p.get("location") or "").lower()),
        )
        key_str = "|".join(norm_key)
        if key_str and key_str not in seen_keys:
            seen_keys.add(key_str)
            deduped.append(p)
            if p.get("source"):
                sources.add(p["source"])

    return {
        "raw_postings": collected,
        "deduped_postings": deduped,
        "error_log": errors,
        "data_sources": sorted(sources),
    }


def broaden_search_node(state: ScoutState) -> dict[str, Any]:
    plan = dict(state.get("search_plan") or {})
    retry_num = int(state.get("retry_count", 0)) + 1
    current_days = int(plan.get("date_range_days", 30))
    plan["date_range_days"] = min(current_days * 2, 90)

    variants = list(plan.get("role_variants") or [state.get("role", "")])
    base_role = state.get("role", "")
    short_terms = [w for w in base_role.split() if len(w) > 2]
    if short_terms and short_terms[-1] not in variants:
        variants.append(short_terms[-1])
    plan["role_variants"] = variants[:3]

    if retry_num >= 2:
        plan["location"] = ""

    plan["notes"] = f"{plan.get('notes', '')} | Broadened search (attempt {retry_num})".strip(" |")
    return {
        "search_plan": plan,
        "retry_count": retry_num,
    }


def analyse_batch_node(payload: dict[str, Any]) -> dict[str, Any]:
    batch: list[dict[str, Any]] = payload["batch"]
    batch_index: int = payload["batch_index"]
    target_role: str = payload["role"]

    employer_counter: Counter[str] = Counter()
    annual_salaries: list[float] = []
    disclosed_count = 0
    recent_7d = 0

    compact_items = []
    for p in batch:
        comp = (p.get("company") or "Unknown").strip()
        if comp and comp.lower() != "unknown":
            employer_counter[comp] += 1
        if _is_recent_7d(p.get("created")):
            recent_7d += 1
        norm_sal = _normalize_salary(p)
        if norm_sal is not None:
            annual_salaries.append(norm_sal)
            if not p.get("salary_is_predicted", False):
                disclosed_count += 1
        compact_items.append(
            {
                "id": p.get("id", ""),
                "title": p.get("title", ""),
                "description": (p.get("description") or "")[:450],
            }
        )

    system_prompt = (
        "Extract technical and domain skills from these job postings for the target role. "
        "Count each skill at most ONCE per posting, and merge spelling variants (e.g. Postgres and PostgreSQL -> PostgreSQL). "
        "Also list the IDs of postings genuinely relevant to the role and 1-2 notable patterns."
    )
    user_prompt = f"Target role: {target_role}\nPostings JSON:\n{json.dumps(compact_items)}"

    skill_counts: dict[str, int] = {}
    relevant_count = len(batch)
    notable_patterns: list[str] = []

    try:
        extracted: BatchExtraction = _invoke_structured(BatchExtraction, system_prompt, user_prompt)
        for k, v in extracted.skill_mentions.items():
            canon = _canonical_skill(k)
            skill_counts[canon] = skill_counts.get(canon, 0) + int(v)
        if extracted.relevant_posting_ids:
            relevant_count = len(set(extracted.relevant_posting_ids))
        notable_patterns = extracted.notable_patterns[:3]
    except Exception:
        notable_patterns = ["Skill extraction fell back to keyword summary due to LLM error."]

    result = {
        "batch_index": batch_index,
        "posting_count": len(batch),
        "relevant_count": relevant_count,
        "recent_7d_count": recent_7d,
        "employer_counts": dict(employer_counter),
        "annual_salaries": annual_salaries,
        "disclosed_pay_count": disclosed_count,
        "skill_counts": skill_counts,
        "notable_patterns": notable_patterns,
    }
    return {"batch_analyses": [result]}


def merge_and_brief_node(state: ScoutState, store: BaseStore) -> dict[str, Any]:
    batches = state.get("batch_analyses") or []
    total_postings = sum(b.get("posting_count", 0) for b in batches)
    total_recent = sum(b.get("recent_7d_count", 0) for b in batches)
    total_disclosed = sum(b.get("disclosed_pay_count", 0) for b in batches)

    employer_totals: Counter[str] = Counter()
    skill_totals: Counter[str] = Counter()
    all_salaries: list[float] = []
    batch_patterns: list[str] = []

    for b in batches:
        for emp, cnt in b.get("employer_counts", {}).items():
            employer_totals[emp] += cnt
        for sk, cnt in b.get("skill_counts", {}).items():
            skill_totals[_canonical_skill(sk)] += cnt
        all_salaries.extend(b.get("annual_salaries", []))
        batch_patterns.extend(b.get("notable_patterns", []))

    all_salaries.sort()
    median_sal = round(statistics.median(all_salaries), 2) if all_salaries else None
    if len(all_salaries) >= 4:
        qs = statistics.quantiles(all_salaries, n=4)
        p25_sal, p75_sal = round(qs[0], 2), round(qs[2], 2)
    elif all_salaries:
        p25_sal, p75_sal = round(all_salaries[0], 2), round(all_salaries[-1], 2)
    else:
        p25_sal, p75_sal = None, None

    disclosed_pct = round((total_disclosed / total_postings) * 100, 1) if total_postings else 0.0
    top_employers = [emp for emp, _ in employer_totals.most_common(5)]
    top_skills_list = [
        {
            "skill": sk,
            "count": cnt,
            "share_pct": round((cnt / max(total_postings, 1)) * 100, 1),
        }
        for sk, cnt in skill_totals.most_common(10)
    ]

    metrics_snapshot = {
        "role": state.get("role", ""),
        "location": state.get("location", ""),
        "currency": state.get("currency", "USD"),
        "total_postings_analysed": total_postings,
        "recent_7d_postings": total_recent,
        "top_employers": top_employers,
        "disclosed_count": total_disclosed,
        "disclosed_share_pct": disclosed_pct,
        "median_salary": median_sal,
        "p25_salary": p25_sal,
        "p75_salary": p75_sal,
        "top_skills": top_skills_list,
        "batch_patterns": batch_patterns[:8],
        "questions_asked": state.get("clarification_questions", []),
        "answers_given": state.get("clarification_answers", []),
        "retries_used": state.get("retry_count", 0),
        "data_sources": sorted(set(state.get("data_sources") or [])),
        "search_plan": state.get("search_plan") or {},
        "errors": (state.get("error_log") or [])[:5],
    }

    system_prompt = (
        "You are a senior talent market analyst at Joveo writing a concise, evidence-backed MarketBrief for a client. "
        "Use ONLY the exact numbers provided in the metrics snapshot. Do not invent postings or salaries. "
        "Assign confidence tags honestly: High (>=25 postings with consistent evidence), Medium (10-24 postings or mixed pay data), "
        "Low (<10 postings or missing pay data). "
        "Choose exactly one hiring_outlook: Favourable, Competitive, or Hard to fill, with a one-line reason. "
        "If total_postings_analysed is 0 or very low, state that clearly in summary, insights (Low confidence), and run_notes."
    )
    user_prompt = f"Metrics snapshot:\n{json.dumps(metrics_snapshot, indent=2)}"

    brief_obj: MarketBrief = _invoke_structured(MarketBrief, system_prompt, user_prompt)
    brief_dict = brief_obj.model_dump()
    brief_md = brief_to_markdown(brief_dict)

    user_id = state.get("user_id") or "default_user"
    store.put(("preferences", user_id), "settings", {"currency": state.get("currency", "USD")})

    return {
        "brief": brief_dict,
        "brief_markdown": brief_md,
    }
