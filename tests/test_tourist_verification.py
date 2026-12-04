from langgraph.graph import END, START, StateGraph

from src.agents.tourist_help.prompts import DEFAULT_EMERGENCY_FALLBACK
from src.agents.tourist_help.verification import help_verification_node
from src.state.app_state import AppState


def test_missing_rag_status_does_not_verify_candidate(monkeypatch):
    monkeypatch.setattr(
        "src.agents.tourist_help.verification.get_verification_llm",
        lambda: None,
    )
    result = help_verification_node({
        "user_query": "Need help",
        "candidate_response": "Tourist Police can assist.",
        "retrieved_context": "Tourist Police: 126.",
        "help_domain": "emergency",
    })

    assert result["is_verified"] is not True


def test_error_status_returns_emergency_fallback_unverified(monkeypatch):
    monkeypatch.setattr(
        "src.agents.tourist_help.verification.get_verification_llm",
        lambda: None,
    )
    result = help_verification_node({
        "rag_status": "error",
        "user_query": "Need help",
        "candidate_response": "Tourist Police can assist.",
        "retrieved_context": "",
        "help_domain": "emergency",
    })

    assert result["response"] == DEFAULT_EMERGENCY_FALLBACK
    assert result["is_verified"] is not True


def test_answered_status_preserves_grounded_response(monkeypatch):
    monkeypatch.setattr(
        "src.agents.tourist_help.verification.get_verification_llm",
        lambda: None,
    )
    result = help_verification_node({
        "rag_status": "answered",
        "user_query": "Need Tourist Police in Luxor",
        "retrieved_context": "Tourist Police nationwide: 126.",
        "candidate_response": "Call the Egyptian Tourist Police directly at 126.",
        "help_domain": "emergency",
        "messages": [("user", "Need Tourist Police in Luxor")],
    })

    assert result["is_verified"] is True
    assert result["verified_response"] == "Call the Egyptian Tourist Police directly at 126."


def test_tourist_help_state_keys_reach_next_graph_node():
    observed = {}

    def set_status(_state):
        return {"rag_status": "error", "out_of_scope": False}

    def read_status(state):
        observed["rag_status"] = state.get("rag_status")
        observed["out_of_scope"] = state.get("out_of_scope")
        return {}

    graph = StateGraph(AppState)
    graph.add_node("set_status", set_status)
    graph.add_node("read_status", read_status)
    graph.add_edge(START, "set_status")
    graph.add_edge("set_status", "read_status")
    graph.add_edge("read_status", END)

    graph.compile().invoke({})

    assert observed == {"rag_status": "error", "out_of_scope": False}
