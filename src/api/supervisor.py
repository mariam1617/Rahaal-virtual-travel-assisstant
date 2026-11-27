# app/api/supervisor.py
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from langgraph.checkpoint.memory import MemorySaver

from src.runner import owner_key_for, run_turn
from src.agents.supervisor.graph import create_supervisor_graph

router = APIRouter(prefix="/supervisor", tags=["Supervisor Agent"])

# Compile the supervisor graph once at module load
supervisor_app = create_supervisor_graph()

# Pydantic schemas for strict payload validation
class ChatRequest(BaseModel):
    user_id: str
    message: str
    session_id: str
    coordinates: dict[str, float] | None = None

class ChatResponse(BaseModel):
    response: str
    routed_to: str
    current_location: str | None = None
    confidence: float | None = None
    intent: str | None = None
    is_egypt_scoped: bool | None = None

@router.post("/chat", response_model=ChatResponse)
def supervisor_chat(request: ChatRequest):
    """
    Main entry point for user inquiries. 
    Synchronously routes the request through the Supervisor LangGraph.
    """
    # Execute the graph (Dev 4)
    final_state = run_turn(
        supervisor_app,
        request.message,
        owner_key=owner_key_for(request.user_id, request.session_id),
        config={"configurable": {"thread_id": f"supervisor-api-{request.session_id}"}},
        extra={
            "user_id": request.user_id,
            "session_id": request.session_id,
            "current_intent": "unclassified",
            "raw_coordinates": request.coordinates,
        },
    )
    
    response_text = final_state.get(
        "response",
        f"Request routed to {final_state.get('next_agent', 'specialist')}."
    )
    routed_to = final_state.get("next_agent", "unknown")
    
    return ChatResponse(
        response=response_text,
        routed_to=routed_to,
        current_location=final_state.get("current_location"),
        confidence=final_state.get("confidence"),
        intent=final_state.get("intent"),
        is_egypt_scoped=final_state.get("is_egypt_scoped"),
    )
