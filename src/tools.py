import json
import os
import time
from typing import Any
import httpx
from langchain_core.tools import tool

COUNTRY_CURRENCY_MAP = {
    "us": "USD",
    "in": "INR",
    "gb": "GBP",
    "ca": "CAD",
    "au": "AUD",
    "de": "EUR",
    "fr": "EUR",
    "nl": "EUR",
    "sg": "SGD",
}


def _http_get_with_retry(url: str, params: dict[str, Any] | None = None, timeout: float = 15.0) -> dict[str, Any]:
    last_error = None
    for attempt in range(3):
        try:
            with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                response = client.get(url, params=params)
                if response.status_code == 429:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                response.raise_for_status()
                return response.json()
        except Exception as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(1.0 * (attempt + 1))
    raise RuntimeError(f"HTTP request failed for {url}: {last_error}")


def _fetch_adzuna(
    query: str,
    location: str,
    country_code: str,
    max_days_old: int,
    results_per_page: int,
    page: int,
) -> tuple[list[dict[str, Any]], str | None]:
    app_id = os.getenv("ADZUNA_APP_ID", "").strip()
    app_key = os.getenv("ADZUNA_APP_KEY", "").strip()
    if not app_id or not app_key:
        return [], "ADZUNA_APP_ID or ADZUNA_APP_KEY not configured."

    country = (country_code or "us").lower()
    url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"
    params: dict[str, Any] = {
        "app_id": app_id,
        "app_key": app_key,
        "what": query,
        "results_per_page": min(max(results_per_page, 1), 50),
        "max_days_old": max(max_days_old, 1),
        "content-type": "application/json",
    }
    if location and location.lower() not in {"remote", "anywhere", "any"}:
        params["where"] = location

    try:
        data = _http_get_with_retry(url, params=params)
        currency = COUNTRY_CURRENCY_MAP.get(country, "USD")
        postings = []
        for item in data.get("results", []):
            company_obj = item.get("company") or {}
            loc_obj = item.get("location") or {}
            postings.append(
                {
                    "id": f"adzuna_{item.get('id', '')}",
                    "title": item.get("title", ""),
                    "company": company_obj.get("display_name", "Unknown"),
                    "location": loc_obj.get("display_name", location or "Unknown"),
                    "created": item.get("created"),
                    "salary_min": item.get("salary_min"),
                    "salary_max": item.get("salary_max"),
                    "salary_is_predicted": str(item.get("salary_is_predicted", "0")) == "1",
                    "salary_currency": currency,
                    "salary_period": "annual",
                    "description": (item.get("description") or "")[:1200],
                    "redirect_url": item.get("redirect_url"),
                    "source": "adzuna",
                }
            )
        return postings, None
    except Exception as exc:
        return [], f"Adzuna error: {exc}"


def _fetch_themuse(query: str, location: str, page: int) -> tuple[list[dict[str, Any]], str | None]:
    url = "https://www.themuse.com/api/public/jobs"
    params: dict[str, Any] = {"page": max(page - 1, 0)}
    if location and location.lower() not in {"remote", "anywhere", "any"}:
        params["location"] = location
    try:
        data = _http_get_with_retry(url, params=params)
        query_terms = [t for t in query.lower().split() if len(t) > 2]
        postings = []
        for item in data.get("results", []):
            title = item.get("name", "")
            contents = item.get("contents", "")
            haystack = f"{title} {contents}".lower()
            if query_terms and not any(term in haystack for term in query_terms):
                continue
            locs = [loc.get("name", "") for loc in item.get("locations", []) if loc.get("name")]
            company_obj = item.get("company") or {}
            refs = item.get("refs") or {}
            postings.append(
                {
                    "id": f"themuse_{item.get('id', '')}",
                    "title": title,
                    "company": company_obj.get("name", "Unknown"),
                    "location": ", ".join(locs) if locs else (location or "Unknown"),
                    "created": item.get("publication_date"),
                    "salary_min": None,
                    "salary_max": None,
                    "salary_is_predicted": False,
                    "salary_currency": "USD",
                    "salary_period": "annual",
                    "description": contents[:1200],
                    "redirect_url": refs.get("landing_page"),
                    "source": "themuse",
                }
            )
        return postings, None
    except Exception as exc:
        return [], f"TheMuse error: {exc}"


def _fetch_remotive(query: str, limit: int) -> tuple[list[dict[str, Any]], str | None]:
    url = "https://remotive.com/api/remote-jobs"
    params = {"search": query, "limit": min(limit, 50)}
    try:
        data = _http_get_with_retry(url, params=params)
        postings = []
        for item in data.get("jobs", []):
            postings.append(
                {
                    "id": f"remotive_{item.get('id', '')}",
                    "title": item.get("title", ""),
                    "company": item.get("company_name", "Unknown"),
                    "location": item.get("candidate_required_location", "Remote"),
                    "created": item.get("publication_date"),
                    "salary_min": None,
                    "salary_max": None,
                    "salary_is_predicted": False,
                    "salary_currency": "USD",
                    "salary_period": "annual",
                    "description": (item.get("description") or "")[:1200],
                    "redirect_url": item.get("url"),
                    "source": "remotive",
                }
            )
        return postings, None
    except Exception as exc:
        return [], f"Remotive error: {exc}"


def _fetch_arbeitnow(query: str, location: str) -> tuple[list[dict[str, Any]], str | None]:
    url = "https://www.arbeitnow.com/api/job-board-api"
    try:
        data = _http_get_with_retry(url)
        query_terms = [t for t in query.lower().split() if len(t) > 2]
        loc_lower = (location or "").lower()
        postings = []
        for item in data.get("data", []):
            title = item.get("title", "")
            desc = item.get("description", "")
            item_loc = item.get("location", "")
            haystack = f"{title} {desc}".lower()
            if query_terms and not any(term in haystack for term in query_terms):
                continue
            if loc_lower and loc_lower not in {"remote", "anywhere", "any"}:
                if loc_lower not in item_loc.lower() and not item.get("remote", False):
                    continue
            postings.append(
                {
                    "id": f"arbeitnow_{item.get('slug', '')}",
                    "title": title,
                    "company": item.get("company_name", "Unknown"),
                    "location": item_loc or "Remote",
                    "created": str(item.get("created_at", "")),
                    "salary_min": None,
                    "salary_max": None,
                    "salary_is_predicted": False,
                    "salary_currency": "EUR",
                    "salary_period": "annual",
                    "description": desc[:1200],
                    "redirect_url": item.get("url"),
                    "source": "arbeitnow",
                }
            )
        return postings[:50], None
    except Exception as exc:
        return [], f"Arbeitnow error: {exc}"


@tool(description="Search public job boards for real job postings matching a role query and location.")
def search_jobs_api(
    query: str,
    location: str = "",
    country_code: str = "us",
    max_days_old: int = 30,
    results_per_page: int = 25,
    page: int = 1,
) -> str:
    errors: list[str] = []
    postings, err = _fetch_adzuna(
        query=query,
        location=location,
        country_code=country_code,
        max_days_old=max_days_old,
        results_per_page=results_per_page,
        page=page,
    )
    if err:
        errors.append(err)

    if not postings:
        muse_postings, muse_err = _fetch_themuse(query=query, location=location, page=page)
        if muse_err:
            errors.append(muse_err)
        postings.extend(muse_postings)

    if not postings:
        rem_postings, rem_err = _fetch_remotive(query=query, limit=results_per_page)
        if rem_err:
            errors.append(rem_err)
        postings.extend(rem_postings)

    if not postings:
        arb_postings, arb_err = _fetch_arbeitnow(query=query, location=location)
        if arb_err:
            errors.append(arb_err)
        postings.extend(arb_postings)

    return json.dumps(
        {
            "count": len(postings),
            "postings": postings,
            "errors": errors,
        }
    )
