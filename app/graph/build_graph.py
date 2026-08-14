from functools import lru_cache

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.config import settings
from app.graph.nodes import (
    evaluator_node,
    fallback_node,
    generator_node,
    increment_retry_node,
    orchestrator_node,
    query_rewriter_node,
    rerank_node,
    retrieve_node,
)
from app.graph.state import GraphState


def _route_after_rewriter(state: GraphState) -> str:
    # A retry loop re-enters through the rewriter (it may re-rewrite with
    # fresh context) but already knows retrieval is needed - skip the
    # orchestrator's decision on retries, it was already made.
    return "retrieve" if state["retry_count"] > 0 else "orchestrator"


def _route_after_orchestrator(state: GraphState) -> str:
    return "retrieve" if state["needs_rag"] else "generator"


def _route_after_evaluator(state: GraphState) -> str:
    if state["docs_sufficient"]:
        return "generator"
    if state["retry_count"] < settings.max_retries:
        return "increment_retry"
    return "fallback"


def build_graph() -> CompiledStateGraph:
    graph = StateGraph(GraphState)

    graph.add_node("query_rewriter", query_rewriter_node)
    graph.add_node("orchestrator", orchestrator_node)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("rerank", rerank_node)
    graph.add_node("evaluator", evaluator_node)
    graph.add_node("generator", generator_node)
    graph.add_node("increment_retry", increment_retry_node)
    graph.add_node("fallback", fallback_node)

    graph.add_edge(START, "query_rewriter")
    graph.add_conditional_edges(
        "query_rewriter", _route_after_rewriter, {"retrieve": "retrieve", "orchestrator": "orchestrator"}
    )
    graph.add_conditional_edges(
        "orchestrator", _route_after_orchestrator, {"retrieve": "retrieve", "generator": "generator"}
    )
    graph.add_edge("retrieve", "rerank")
    graph.add_edge("rerank", "evaluator")
    graph.add_conditional_edges(
        "evaluator",
        _route_after_evaluator,
        {"generator": "generator", "increment_retry": "increment_retry", "fallback": "fallback"},
    )
    graph.add_edge("increment_retry", "query_rewriter")
    graph.add_edge("generator", END)
    graph.add_edge("fallback", END)

    return graph.compile()


@lru_cache(maxsize=1)
def get_compiled_graph() -> CompiledStateGraph:
    return build_graph()
