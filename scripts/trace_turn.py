"""Usage: python scripts/trace_turn.py "Plan 3 days in Luxor, budget $400" [--thread T] [--resume approve|reject]"""

import argparse
import os
import sys

for key in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY"):
    os.environ.pop(key, None)
os.environ.setdefault("RAG_USE_LLM", "0")
os.environ.setdefault("GEOCODER_PROVIDER", "mock")
sys.path.insert(0, ".")


def _disable_llms():
    import importlib

    for module_name, function_name in (
        ("src.agents.supervisor.router", "get_router_llm"),
        ("src.agents.feedback.router", "get_feedback_router_llm"),
        ("src.agents.tourist_help.verification", "get_verification_llm"),
        ("src.rag.tourist_rag.answer", "get_answer_llm"),
    ):
        module = importlib.import_module(module_name)
        setattr(module, function_name, lambda: None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("text", nargs="?", default="")
    parser.add_argument("--thread", default="trace-1")
    parser.add_argument("--resume", choices=["approve", "reject"])
    args = parser.parse_args()
    _disable_llms()

    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.types import Command

    from src.agents.supervisor.graph import create_supervisor_graph

    graph = create_supervisor_graph(checkpointer=MemorySaver())
    config = {
        "configurable": {"thread_id": args.thread},
        "recursion_limit": 40,
    }
    inp = (
        Command(resume={"approved": args.resume == "approve"})
        if args.resume
        else {"messages": [("user", args.text)]}
    )
    for chunk in graph.stream(inp, config, stream_mode="updates"):
        for node, update in chunk.items():
            if node == "__interrupt__":
                print("  PAUSED: waiting for approval (interrupt)")
                continue
            keys = sorted(update) if isinstance(update, dict) else update
            print(f"{node:30} wrote {keys}")
    state = graph.get_state(config).values
    plan = state.get("current_plan")
    if plan is None:
        plan_summary = None
    else:
        status = plan.get("status") if isinstance(plan, dict) else plan.status
        days = plan.get("days", []) if isinstance(plan, dict) else plan.days
        plan_summary = (status, len(days), "days")
    print(
        "-> plan:",
        plan_summary,
        "| approval:",
        state.get("approval_status"),
        "| next_agent:",
        state.get("next_agent"),
    )


if __name__ == "__main__":
    main()
