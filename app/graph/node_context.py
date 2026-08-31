from contextvars import ContextVar

# Set by _instrumented() (build_graph.py) around each node's execution, read
# by LoggingLLMProvider so it can tag an LLM call with the request/node that
# made it - without threading request_id/node through every node function's
# signature and every llm.complete()/stream() call site.
current_node_context: ContextVar[tuple[str | None, str] | None] = ContextVar(
    "current_node_context", default=None
)
