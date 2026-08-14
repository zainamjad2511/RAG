import logging
import time
from collections.abc import Awaitable, Callable
from functools import lru_cache
from typing import Any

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

logger = logging.getLogger("agentic_rag.graph")

NodeFn = Callable[[GraphState], Awaitable[dict]]


def _summarize(value: Any) -> Any:
    """Keep log lines readable - full chunk lists/long text would flood
    the log, so summarize them instead of dropping the field entirely."""
    if isinstance(value, list):
        return f"<{len(value)} items>"
    if isinstance(value, str) and len(value) > 150:
        return value[:150] + "..."
    return value


def _instrumented(name: str, node_fn: NodeFn) -> NodeFn:
    """Wrap a node with start/end/timing/output logging. Applied once per
    node at registration time (below) so every node - current and future -
    gets this for free without editing the node's own file."""

    async def wrapped(state: GraphState) -> dict:
        session_id = state.get("session_id")
        logger.info(
            "session=%s node=%s START",
            session_id,
            name,
            extra={"event": "node_start", "session_id": session_id, "node": name},
        )
        t0 = time.perf_counter()
        update = await node_fn(state)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        summary = {k: _summarize(v) for k, v in update.items()}
        logger.info(
            "session=%s node=%s END elapsed=%.0fms update=%s",
            session_id,
            name,
            elapsed_ms,
            summary,
            extra={
                "event": "node_end",
                "session_id": session_id,
                "node": name,
                "elapsed_ms": round(elapsed_ms, 1),
                "update": summary,
            },
        )
        return update

    return wrapped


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

    graph.add_node("query_rewriter", _instrumented("query_rewriter", query_rewriter_node))
    graph.add_node("orchestrator", _instrumented("orchestrator", orchestrator_node))
    graph.add_node("retrieve", _instrumented("retrieve", retrieve_node))
    graph.add_node("rerank", _instrumented("rerank", rerank_node))
    graph.add_node("evaluator", _instrumented("evaluator", evaluator_node))
    graph.add_node("generator", _instrumented("generator", generator_node))
    graph.add_node("increment_retry", _instrumented("increment_retry", increment_retry_node))
    graph.add_node("fallback", _instrumented("fallback", fallback_node))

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
