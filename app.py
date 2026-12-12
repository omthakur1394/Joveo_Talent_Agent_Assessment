import json
import uuid
import streamlit as st
from dotenv import load_dotenv
from langgraph.checkpoint.memory import MemorySaver
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command
from src.graph import build_graph

load_dotenv(override=True)

st.set_page_config(page_title="Talent Market Scout Agent", layout="wide")
st.title("Talent Market Scout Agent")
st.caption("Human-in-the-loop LangGraph agent for evidence-backed hiring briefs")

if "checkpointer" not in st.session_state:
    st.session_state.checkpointer = MemorySaver()
if "store" not in st.session_state:
    st.session_state.store = InMemoryStore()
if "graph" not in st.session_state:
    st.session_state.graph = build_graph(
        checkpointer=st.session_state.checkpointer,
        store=st.session_state.store,
    )
if "thread_id" not in st.session_state:
    st.session_state.thread_id = None
if "result" not in st.session_state:
    st.session_state.result = None

with st.sidebar:
    st.header("Hiring Request")
    role = st.text_input("Role", placeholder="e.g. Data Analyst or Engineer")
    location = st.text_input("Location", placeholder="e.g. Bangalore or Texas")
    seniority = st.text_input("Seniority (optional)", placeholder="e.g. Senior")
    work_mode = st.selectbox("Work Mode (optional)", ["", "Remote", "Hybrid", "On-site"])
    currency = st.text_input("Currency (optional)", placeholder="e.g. USD, INR")
    require_plan_approval = st.checkbox("Pause to approve search plan", value=False)
    start_btn = st.button("Run Scout Agent", type="primary", use_container_width=True)

if start_btn:
    if not role.strip() or not location.strip():
        st.error("Please enter both a Role and a Location.")
    else:
        st.session_state.thread_id = str(uuid.uuid4())
        config = {"configurable": {"thread_id": st.session_state.thread_id}}
        with st.spinner("Scouting talent market..."):
            st.session_state.result = st.session_state.graph.invoke(
                {
                    "user_id": "web_user",
                    "role": role.strip(),
                    "location": location.strip(),
                    "seniority": seniority.strip() or None,
                    "work_mode": work_mode or None,
                    "currency": currency.strip(),
                    "require_plan_approval": require_plan_approval,
                    "batch_analyses": [],
                    "error_log": [],
                    "data_sources": [],
                },
                config=config,
            )

res = st.session_state.result
if res:
    if "__interrupt__" in res:
        intr = res["__interrupt__"][0].value
        intr_type = intr.get("type")
        config = {"configurable": {"thread_id": st.session_state.thread_id}}
        if intr_type == "clarification":
            st.warning("The request needs clarification before searching.")
            questions = intr.get("questions", [])
            with st.form("clarify_form"):
                answers = []
                for idx, q in enumerate(questions):
                    answers.append(st.text_input(q, key=f"q_{idx}"))
                submitted = st.form_submit_button("Resume Agent")
            if submitted:
                with st.spinner("Resuming search and analysis..."):
                    st.session_state.result = st.session_state.graph.invoke(
                        Command(resume={"answers": answers}),
                        config=config,
                    )
                st.rerun()
        elif intr_type == "plan_approval":
            st.info("Review the proposed search plan before fetching postings.")
            plan = intr.get("plan", {})
            with st.form("plan_form"):
                loc_edit = st.text_input("Location", value=plan.get("location", ""))
                variants_edit = st.text_input(
                    "Role variants (comma-separated)",
                    value=", ".join(plan.get("role_variants", [])),
                )
                approved = st.form_submit_button("Approve & Fetch")
            if approved:
                updated_plan = {
                    "location": loc_edit.strip(),
                    "role_variants": [v.strip() for v in variants_edit.split(",") if v.strip()],
                }
                with st.spinner("Fetching and analysing postings..."):
                    st.session_state.result = st.session_state.graph.invoke(
                        Command(resume={"plan": updated_plan}),
                        config=config,
                    )
                st.rerun()
    elif res.get("brief"):
        tab_md, tab_json = st.tabs(["Market Brief (Markdown)", "Structured Output (JSON)"])
        with tab_md:
            st.markdown(res["brief_markdown"])
            st.download_button(
                "Download Markdown",
                data=res["brief_markdown"],
                file_name="market_brief.md",
                mime="text/markdown",
            )
        with tab_json:
            json_str = json.dumps(res["brief"], indent=2)
            st.json(res["brief"])
            st.download_button(
                "Download JSON",
                data=json_str,
                file_name="market_brief.json",
                mime="application/json",
            )
