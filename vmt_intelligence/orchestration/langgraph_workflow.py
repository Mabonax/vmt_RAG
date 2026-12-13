"""Optional LangGraph retrieve -> answer -> verify workflow."""
from typing import Any, Callable, TypedDict


class ResearchState(TypedDict, total=False):
    question: str
    evidence: list[dict[str, Any]]
    answer: str
    verification: dict[str, Any]
    errors: list[str]


def build_research_graph(retrieve: Callable, answer: Callable, verify: Callable | None = None):
    try:
        from langgraph.graph import END, START, StateGraph
    except ImportError as exc:
        raise RuntimeError("Install requirements-agents.txt to enable LangGraph.") from exc

    def retrieval_node(state: ResearchState):
        try:
            return {"evidence": retrieve(state["question"])}
        except Exception as exc:
            return {"evidence": [], "errors": [f"retrieval:{type(exc).__name__}"]}

    def answer_node(state: ResearchState):
        if not state.get("evidence"):
            return {"answer": "I could not find supporting evidence.", "verification": {"supported": False}}
        try:
            return {"answer": answer(state["question"], state["evidence"])}
        except Exception as exc:
            return {"answer": "", "errors": [*state.get("errors", []), f"answer:{type(exc).__name__}"]}

    def verify_node(state: ResearchState):
        if verify is None or not state.get("answer"):
            return {}
        try:
            return {"verification": verify(state["question"], state["evidence"], state["answer"])}
        except Exception as exc:
            return {"verification": {"supported": False, "error": type(exc).__name__}}

    graph = StateGraph(ResearchState)
    graph.add_node("retrieve", retrieval_node)
    graph.add_node("answer", answer_node)
    graph.add_node("verify", verify_node)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "answer")
    graph.add_edge("answer", "verify")
    graph.add_edge("verify", END)
    return graph.compile()
