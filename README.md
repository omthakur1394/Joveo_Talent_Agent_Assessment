# Talent Market Scout Agent

A human-in-the-loop AI agent built with **LangGraph**, **LangChain**, and **Groq** that turns a hiring request into an evidence-backed talent market brief (JSON + Markdown).

## What It Does
1. **Intake & Long-Term Preferences:** Accepts a hiring request (role, location, optional seniority, work mode, currency) and loads saved user preferences from LangGraph `InMemoryStore`.
2. **Human-in-the-Loop Clarification:** Evaluates whether the request is clear. If ambiguous (e.g., `"Engineer, Texas"`), pauses using `interrupt()`, asks 1–3 targeted questions, and resumes on the same thread via `Command(resume=...)` with `MemorySaver`.
3. **Search Planning & Tool Calling:** Drafts a search plan (title variants, location, country code, date window) with optional plan-approval pause, then uses a Groq LLM bound to the `@tool` `search_jobs_api` to fetch real postings and deduplicate them.
4. **Retry / Broaden Loop:** If fewer than the target threshold of postings are found, broadens the search (wider date window, simpler title variants, wider location) up to **2 retries**.
5. **Parallel Batch Analysis (`Send` API):** Splits postings into batches of 40 and fans out via LangGraph `Send` to extract skills (merging variants like `Postgres` / `PostgreSQL`), recency, top employers, and normalized annual compensation (median + middle 50% IQR).
6. **Structured Brief Output:** Synthesizes a Pydantic-validated `MarketBrief` (with fallback model retry on malformed output) and renders both **JSON** and **Markdown**.

## Project Structure
```text
.
├── app.py                  # Minimal Streamlit web UI handling interrupt/resume
├── cli.py                  # Interactive CLI and sample generator
├── requirements.txt
├── .env.example
├── samples/                # Two sample runs (clear + ambiguous)
└── src/
    ├── formatter.py        # Markdown renderer for MarketBrief
    ├── graph.py            # LangGraph StateGraph, routing, Send fan-out
    ├── nodes.py            # Graph nodes and LLM/metrics logic
    ├── schemas.py          # Pydantic schemas for structured output
    ├── state.py            # Typed ScoutState definition
    └── tools.py            # @tool search_jobs_api (Adzuna + public fallbacks)
```

## Setup
1. **Clone & install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
2. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Fill in your keys in `.env`:
   - `GROQ_API_KEY` (required)
   - `GROQ_MODEL` (default: `openai/gpt-oss-120b`)
   - `GROQ_FALLBACK_MODEL` (default: `openai/gpt-oss-20b`)
   - `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` (recommended; if omitted, `search_jobs_api` automatically falls back to public no-key job boards: The Muse, Remotive, and Arbeitnow).

## How to Run
### 1. Streamlit Web UI (Recommended)
```bash
streamlit run app.py
```

### 2. Interactive CLI
```bash
python cli.py --role "Engineer" --location "Texas"
```
Optional flags: `--seniority`, `--work-mode`, `--currency`, `--approve-plan`.

### 3. Regenerate Sample Runs
```bash
python cli.py --generate-samples
```

## Known Limitations
- **Adzuna credentials:** Adzuna requires both `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`. When `ADZUNA_APP_ID` is missing, fallback APIs (The Muse, Remotive, Arbeitnow) may have limited non-US/local coverage and sparse salary fields.
- **In-memory persistence:** `MemorySaver` and `InMemoryStore` reset when the process restarts; production deployments should swap in SQLite/Postgres checkpointers.
- **Truncated descriptions:** Public job APIs often truncate descriptions (~500–1200 chars), which can undercount niche skills.
