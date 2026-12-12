# Talent Market Scout Agent — Technical Write-Up

## 1. Architecture
The agent is implemented as an explicit LangGraph `StateGraph` backed by a typed `ScoutState(TypedDict)` in `src/state.py`:
- **Nodes:** `intake` → `assess_clarity` → (`clarify` or `plan_search`) → `fetch_postings` → (`broaden_search` or parallel `analyse_batch` via `Send`) → `merge_and_brief`.
- **Routing:**
  1. `route_clarity` inspects `clarification_needed` to either pause at `clarify` or go straight to `plan_search`.
  2. `route_postings` checks `len(deduped_postings) < min_postings_threshold` and `retry_count < 2`. If too few postings are returned, it routes to `broaden_search` (widening the date window, simplifying title variants, and widening geography on retry 2) before re-fetching; otherwise it fans out batches of 40 postings in parallel using LangGraph's `Send` API.
- **Why this structure:** Keeping deterministic math (deduplication, 7-day recency, hourly/monthly-to-annual normalization, median & middle 50% IQR) in Python while delegating ambiguity detection, tool-call orchestration, skill normalization, and brief synthesis to Groq (`openai/gpt-oss-120b` with `openai/gpt-oss-20b` fallback) ensures every number in the final `MarketBrief` traces directly to fetched postings.

## 2. Human-in-the-Loop
Human-in-the-loop pauses are implemented with LangGraph's native `interrupt()` and `MemorySaver` checkpointer:
- **Clarifying Pause (`clarify_node`):** When `assess_clarity` flags an ambiguous request (e.g., `"Engineer, Texas"`), `clarify_node` calls `interrupt({"type": "clarification", "questions": ...})`. Execution checkpoints cleanly on `thread_id`. When the user submits answers in `cli.py` or `app.py`, `graph.invoke(Command(resume={"answers": ...}), config)` resumes from the exact checkpointed node and feeds the answers into `plan_search`.
- **Optional Plan Approval (`plan_search_node`):** When `require_plan_approval=True`, a second `interrupt({"type": "plan_approval", "plan": ...})` lets the user edit location or title variants before any API calls are made.

## 3. Failure Modes (Honest Assessment)
- **Sparse Salary & Regional Data on Fallback APIs:** When `ADZUNA_APP_ID` is unavailable, fallback APIs (The Muse, Remotive, Arbeitnow) rarely disclose salaries and skew toward US/EU remote tech roles. For markets like `"Data Analyst, Bangalore"`, this can yield low posting counts or 0% pay disclosure, which the agent honestly flags with `Low` confidence.
- **Truncated Descriptions:** Job search endpoints return partial descriptions, meaning skills mentioned late in a full JD can be missed.
- **Vague User Answers:** If a user answers a clarifying question with `"anything"`, the agent cannot force specificity and instead documents its default assumption in `run_notes.assumptions`.

## 4. What's Next
With more time, I would:
1. Replace `MemorySaver` / `InMemoryStore` with Postgres-backed persistence for multi-session durability.
2. Add live FX currency conversion so multi-currency postings normalize accurately into the user's target currency.
3. Add an automated evaluation suite testing edge cases (0 postings, >200 postings, mixed hourly/annual pay, and API `429` throttling).
