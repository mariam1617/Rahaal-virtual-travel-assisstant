from typing import Any, Dict

def execute_graph_sync(compiled_graph: Any, input_state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Executes a LangGraph compiled graph synchronously.
   
    """
    try:
        
        result = compiled_graph.invoke(input_state)
        return result
    except Exception as e:
        
        raise RuntimeError(f"Graph execution failed: {str(e)}")


def resume_target(pending: dict, supervisor_graph, planner_graph):
    """Return the graph and config that own this pending interrupt."""
    graph = supervisor_graph if pending.get("use_supervisor") else planner_graph
    return graph, {"configurable": {"thread_id": pending["thread_id"]}}