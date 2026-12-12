import argparse
import json
import os
import uuid
from pathlib import Path
from dotenv import load_dotenv
from langgraph.types import Command
from src.graph import build_graph

load_dotenv(override=True)


def run_interactive(
    role: str,
    location: str,
    seniority: str | None = None,
    work_mode: str | None = None,
    currency: str = "",
    require_plan_approval: bool = False,
) -> dict:
    graph = build_graph()
    thread_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}
    initial_state = {
        "user_id": "cli_user",
        "role": role,
        "location": location,
        "seniority": seniority,
        "work_mode": work_mode,
        "currency": currency,
        "require_plan_approval": require_plan_approval,
        "batch_analyses": [],
        "error_log": [],
        "data_sources": [],
    }
    result = graph.invoke(initial_state, config=config)

    while "__interrupt__" in result:
        intr = result["__interrupt__"][0].value
        intr_type = intr.get("type")
        if intr_type == "clarification":
            questions = intr.get("questions", [])
            print("\nClarifying questions needed:")
            answers = []
            for idx, q in enumerate(questions, 1):
                print(f"  {idx}. {q}")
                ans = input("  Your answer: ").strip()
                answers.append(ans)
            result = graph.invoke(Command(resume={"answers": answers}), config=config)
        elif intr_type == "plan_approval":
            print("\nProposed Search Plan:")
            print(json.dumps(intr.get("plan", {}), indent=2))
            approve = input("Approve plan? (y/n): ").strip().lower()
            if approve == "n":
                new_loc = input("Enter updated location (or leave blank): ").strip()
                payload = {"plan": {"location": new_loc}} if new_loc else {}
                result = graph.invoke(Command(resume=payload), config=config)
            else:
                result = graph.invoke(Command(resume={}), config=config)
        else:
            result = graph.invoke(Command(resume={}), config=config)

    return result


def generate_samples() -> None:
    samples_dir = Path("samples")
    samples_dir.mkdir(exist_ok=True)
    graph = build_graph()

    clear_dir = samples_dir / "clear_data_analyst_bangalore"
    clear_dir.mkdir(exist_ok=True)
    clear_cfg = {"configurable": {"thread_id": "sample_clear_1"}}
    clear_res = graph.invoke(
        {
            "user_id": "sample_user",
            "role": "Data Analyst",
            "location": "Bangalore",
            "seniority": "Mid-level",
            "work_mode": None,
            "currency": "INR",
            "require_plan_approval": False,
            "batch_analyses": [],
            "error_log": [],
            "data_sources": [],
        },
        config=clear_cfg,
    )
    (clear_dir / "brief.json").write_text(json.dumps(clear_res["brief"], indent=2), encoding="utf-8")
    (clear_dir / "brief.md").write_text(clear_res["brief_markdown"], encoding="utf-8")
    (clear_dir / "transcript.json").write_text(
        json.dumps(
            {
                "input": {"role": "Data Analyst", "location": "Bangalore"},
                "clarification_needed": False,
                "questions_asked": clear_res.get("clarification_questions", []),
                "answers_given": clear_res.get("clarification_answers", []),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Saved clear sample -> {clear_dir}")

    amb_dir = samples_dir / "ambiguous_engineer_texas"
    amb_dir.mkdir(exist_ok=True)
    amb_cfg = {"configurable": {"thread_id": "sample_ambiguous_1"}}
    amb_res = graph.invoke(
        {
            "user_id": "sample_user",
            "role": "Engineer",
            "location": "Texas",
            "seniority": None,
            "work_mode": None,
            "currency": "USD",
            "require_plan_approval": False,
            "batch_analyses": [],
            "error_log": [],
            "data_sources": [],
        },
        config=amb_cfg,
    )
    questions_asked = []
    answers_given = []
    if "__interrupt__" in amb_res:
        intr = amb_res["__interrupt__"][0].value
        questions_asked = intr.get("questions", [])
        preset_answers = [
            "Backend Software Engineer (Python / Cloud)",
            "Austin, TX metro area",
            "Mid-to-Senior level, hybrid or on-site",
        ]
        answers_given = preset_answers[: len(questions_asked)]
        amb_res = graph.invoke(Command(resume={"answers": answers_given}), config=amb_cfg)

    (amb_dir / "brief.json").write_text(json.dumps(amb_res["brief"], indent=2), encoding="utf-8")
    (amb_dir / "brief.md").write_text(amb_res["brief_markdown"], encoding="utf-8")
    (amb_dir / "transcript.json").write_text(
        json.dumps(
            {
                "input": {"role": "Engineer", "location": "Texas"},
                "clarification_needed": True,
                "questions_asked": questions_asked,
                "answers_given": answers_given,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Saved ambiguous sample -> {amb_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Talent Market Scout Agent CLI")
    parser.add_argument("--role", type=str, help="Target job role")
    parser.add_argument("--location", type=str, help="Target location")
    parser.add_argument("--seniority", type=str, default=None)
    parser.add_argument("--work-mode", type=str, default=None)
    parser.add_argument("--currency", type=str, default="")
    parser.add_argument("--approve-plan", action="store_true")
    parser.add_argument("--generate-samples", action="store_true")
    args = parser.parse_args()

    if args.generate_samples:
        generate_samples()
        return

    if not args.role or not args.location:
        parser.error("--role and --location are required unless --generate-samples is used.")

    final_state = run_interactive(
        role=args.role,
        location=args.location,
        seniority=args.seniority,
        work_mode=args.work_mode,
        currency=args.currency,
        require_plan_approval=args.approve_plan,
    )
    print("\n" + final_state["brief_markdown"])


if __name__ == "__main__":
    main()
