from typing import Any


def brief_to_markdown(brief: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# Talent Market Brief: {brief.get('role', '')} ({brief.get('location', '')})")
    lines.append("")
    lines.append(f"**Hiring Outlook:** `{brief.get('hiring_outlook', 'N/A')}` — {brief.get('outlook_reason', '')}")
    lines.append("")
    lines.append("## Summary")
    lines.append(brief.get("summary", ""))
    lines.append("")

    demand = brief.get("demand_stats", {})
    comp = brief.get("compensation_stats", {})
    lines.append("## Market Snapshot")
    lines.append(f"- **Postings Analysed:** {demand.get('total_postings_analysed', 0)} ({demand.get('recent_7d_postings', 0)} in last 7 days)")
    employers = demand.get("top_employers") or []
    lines.append(f"- **Top Hiring Employers:** {', '.join(employers) if employers else 'None disclosed'}")
    lines.append(
        f"- **Pay Disclosure:** {comp.get('disclosed_share_pct', 0)}% ({comp.get('disclosed_count', 0)} postings, {comp.get('currency', 'USD')} {comp.get('period', 'annual')})"
    )
    if comp.get("median_salary") is not None:
        lines.append(
            f"- **Salary Band (Middle 50% / Median):** {comp.get('p25_salary')} – {comp.get('p75_salary')} (Median: {comp.get('median_salary')})"
        )
    else:
        lines.append("- **Salary Band:** Insufficient disclosed salary data")
    lines.append("")

    lines.append("## Key Insights")
    for ins in brief.get("insights", []):
        lines.append(
            f"- **[{ins.get('confidence', 'Low')}] {ins.get('title', '')}** *(n={ins.get('posting_count', 0)} postings)*: {ins.get('detail', '')}"
        )
    lines.append("")

    skills = brief.get("top_skills", [])
    if skills:
        lines.append("## Top Requested Skills")
        for sk in skills:
            lines.append(f"- **{sk.get('skill', '')}**: {sk.get('count', 0)} postings ({sk.get('share_pct', 0)}%)")
        lines.append("")

    rec = brief.get("recommendations", {})
    lines.append("## Recommendations")
    lines.append(f"- **Suggested Job Title:** {rec.get('suggested_title', '')}")
    lines.append(f"- **Recommended Salary Band:** {rec.get('salary_band', '')}")
    rec_skills = rec.get("top_skills") or []
    lines.append(f"- **Lead Skills for JD:** {', '.join(rec_skills)}")
    lines.append("")

    rn = brief.get("run_notes", {})
    lines.append("## Run Notes")
    lines.append(f"- **Postings Analysed:** {rn.get('postings_analysed', 0)}")
    lines.append(f"- **Search Retries Used:** {rn.get('retries_used', 0)}")
    lines.append(f"- **Data Sources:** {', '.join(rn.get('data_sources') or []) or 'None'}")
    qs = rn.get("questions_asked") or []
    ans = rn.get("answers_given") or []
    if qs:
        lines.append("- **Clarifying Q&A:**")
        for q, a in zip(qs, ans):
            lines.append(f"  - *Q:* {q} | *A:* {a}")
    assumptions = rn.get("assumptions") or []
    if assumptions:
        lines.append("- **Assumptions:**")
        for item in assumptions:
            lines.append(f"  - {item}")
    lines.append("")
    return "\n".join(lines)
