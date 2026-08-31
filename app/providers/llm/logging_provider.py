import time
from typing import AsyncIterator

from app.config import get_log_store
from app.graph.node_context import current_node_context
from app.providers.llm.base import LLMProvider


class LoggingLLMProvider(LLMProvider):
    """Wraps any LLMProvider so every prompt/response pair it handles gets
    persisted, tagged with the request_id/node that made the call (read
    from the contextvar _instrumented() sets around each node's execution
    in build_graph.py). The only place LLM calls are logged - node code
    itself never changes, same "one central point" approach node-level
    tracing already uses."""

    def __init__(self, inner: LLMProvider) -> None:
        self._inner = inner

    def _context(self) -> tuple[str | None, str]:
        ctx = current_node_context.get()
        return ctx if ctx is not None else (None, "unknown")

    async def complete(self, prompt: str, *, system: str | None = None, temperature: float | None = None) -> str:
        request_id, node = self._context()
        t0 = time.perf_counter()
        response = await self._inner.complete(prompt, system=system, temperature=temperature)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        if request_id:
            get_log_store().log_llm_call(request_id, node, system, prompt, response, round(elapsed_ms, 1))
        return response

    async def stream(self, prompt: str, *, system: str | None = None) -> AsyncIterator[str]:
        request_id, node = self._context()
        t0 = time.perf_counter()
        chunks: list[str] = []
        async for chunk in self._inner.stream(prompt, system=system):
            chunks.append(chunk)
            yield chunk
        elapsed_ms = (time.perf_counter() - t0) * 1000
        if request_id:
            get_log_store().log_llm_call(
                request_id, node, system, prompt, "".join(chunks), round(elapsed_ms, 1)
            )
