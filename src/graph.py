from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.store.memory import InMemoryStore
from langgraph.types import Send
from src.nodes import (
    analyse_batch_node,
    assess_clarity_node,
    broaden_search_node,
    clarify_node,
    fetch_postings_node,
    intake_node,
    merge_and_brief_node,
    plan_search_node,
)
from src.state import ScoutState


def route_clarity(state: ScoutState) -> str:
    if state.get("clarification_needed"):
        return "clarify"
    return "plan_search"


def route_postings(state: ScoutState) -> str | list[Send]:
    postings = state.get("deduped_postings") or []
    threshold = int(state.get("min_postings_threshold", 10))
    retries = int(state.get("retry_count", 0))
    if len(postings) < threshold and retries < 2:
        return "broaden_search"
    role = state.get("role", "")
    batch_size = 40
    if not postings:
        return [Send("analyse_batch", {"batch": [], "batch_index": 0, "role": role})]
    batches = [postings[i : i + batch_size] for i in range(0, len(postings), batch_size)]
    return [
        Send("analyse_batch", {"batch": b, "batch_index": idx, "role": role})
        for idx, b in enumerate(batches)
    ]


def build_graph(checkpointer=None, store=None):
    builder = StateGraph(ScoutState)
    builder.add_node("intake", intake_node)
    builder.add_node("assess_clarity", assess_clarity_node)
    builder.add_node("clarify", clarify_node)
    builder.add_node("plan_search", plan_search_node)
    builder.add_node("fetch_postings", fetch_postings_node)
    builder.add_node("broaden_search", broaden_search_node)
    builder.add_node("analyse_batch", analyse_batch_node)
    builder.add_node("merge_and_brief", merge_and_brief_node)

    builder.add_edge(START, "intake")
    builder.add_edge("intake", "assess_clarity")
    builder.add_conditional_edges(
        "assess_clarity",
        route_clarity,
        {
            "clarify": "clarify",
            "plan_search": "plan_search",
        },
    )
    builder.add_edge("clarify", "plan_search")
    builder.add_edge("plan_search", "fetch_postings")
    builder.add_conditional_edges(
        "fetch_postings",
        route_postings,
        ["broaden_search", "analyse_batch"],
    )
    builder.add_edge("broaden_search", "fetch_postings")
    builder.add_edge("analyse_batch", "merge_and_brief")
    builder.add_edge("merge_and_brief", END)

    return builder.compile(
        checkpointer=checkpointer or MemorySaver(),
        store=store or InMemoryStore(),
    )
