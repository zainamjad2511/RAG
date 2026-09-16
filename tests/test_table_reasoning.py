from unittest.mock import AsyncMock, patch

import pytest

from app.graph.nodes.table_reasoning import _safe_eval, table_reasoning_node
from app.providers.vectorstore.base import RetrievedChunk

def test_safe_eval_basic_math():
    variables = {"a": 10, "b": 5}
    assert _safe_eval("a + b", variables) == 15
    assert _safe_eval("a - b", variables) == 5
    assert _safe_eval("a * b", variables) == 50
    assert _safe_eval("a / b", variables) == 2
    assert _safe_eval("a ** 2", variables) == 100
    assert _safe_eval("-a", variables) == -10
    assert _safe_eval("+b", variables) == 5
    assert _safe_eval("(a + b) * 2", variables) == 30

def test_safe_eval_security_isolation():
    variables = {"a": 10}
    
    # import os is a statement, not an eval expression
    with pytest.raises(SyntaxError):
        _safe_eval("import os", variables)
        
    # Calling a function (Call node) is not supported
    with pytest.raises(ValueError, match="Unsupported syntax"):
        _safe_eval("__import__('os')", variables)
        
    # Attribute access (Attribute node) is not supported
    with pytest.raises(ValueError, match="Unsupported syntax"):
        _safe_eval("a.__class__", variables)

    # Undefined variable
    with pytest.raises(ValueError, match="Undefined variable: c"):
        _safe_eval("a + c", variables)


# --- table_reasoning_node end-to-end -----------------------------------------
#
# Real bug found live: SYSTEM_PROMPT's own example JSON
# ({"variables": {...}, "expression": "..."}) was never escaped for
# str.format() - the literal braces were parsed as format fields too, so
# .format(context=..., query=...) raised KeyError('"variables"') on every
# single real invocation. The _safe_eval-only tests above never caught this,
# since they call _safe_eval() directly and never go through the node at all.

def _chunk_with_table() -> RetrievedChunk:
    return RetrievedChunk(
        id="c1",
        text="See the table below.",
        metadata={"table_id": "t1", "source_filename": "handbook.pdf", "page_no": 4},
        score=1.0,
    )


async def test_table_reasoning_node_builds_the_prompt_without_crashing():
    """The bug above meant this raised KeyError before the LLM was ever
    called - this test's whole point is exercising SYSTEM_PROMPT.format()
    for real, not just _safe_eval() in isolation."""
    mock_llm = AsyncMock()
    mock_llm.complete.return_value = '{"variables": {"pto_limit": 120, "accrued": 45}, "expression": "pto_limit - accrued"}'

    with (
        patch("app.graph.nodes.table_reasoning.get_llm_provider", return_value=mock_llm),
        patch("app.graph.nodes.table_reasoning.build_context", return_value=("TABLE: some markdown", [])),
    ):
        result = await table_reasoning_node({"query": "How much PTO is left?", "retrieved_docs": [_chunk_with_table()]})

    assert result == {"reasoning_output": "Calculation result: 75.0 (Expression: pto_limit - accrued)"}


async def test_table_reasoning_node_skips_when_no_table_is_present():
    chunk = RetrievedChunk(id="c1", text="No tables here.", metadata={}, score=1.0)

    result = await table_reasoning_node({"query": "hi", "retrieved_docs": [chunk]})

    assert result == {"reasoning_output": None}
