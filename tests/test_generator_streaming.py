import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.graph.nodes.generator import generator_node
from app.graph.state import GraphState


@pytest.fixture
def mock_get_stream_writer():
    with patch("app.graph.nodes.generator.get_stream_writer") as mock:
        writer = MagicMock()
        mock.return_value = writer
        yield mock


@pytest.mark.asyncio
async def test_generator_rag_streaming(mock_get_stream_writer):
    # Setup mock LLM
    mock_llm = MagicMock()
    
    async def mock_stream(prompt, system=None):
        chunks = ["Employees ", "accrue ", "192 ", "hours ", "[1]."]
        for chunk in chunks:
            yield chunk
            
    mock_llm.stream = mock_stream
    
    with patch("app.graph.nodes.generator.get_llm_provider", return_value=mock_llm):
        from types import SimpleNamespace
        state = {
            "query": "What are the hours?",
            "rewritten_query": None,
            "history": [],
            "retrieved_docs": [
                SimpleNamespace(index=1, text="Employees accrue 192 hours.", metadata={"source_filename": "guide.pdf", "doc_title": "Guide", "page_no": 32})
            ]
        }
        
        result = await generator_node(state)

        # A {"type": "start"} signal must be the *first* thing on the
        # writer, before any token - it's what lets chat.py show the
        # "Writing the answer..." status before the answer starts
        # appearing, instead of after it (LangGraph's "updates" event for
        # this node only fires once it's already finished).
        writer = mock_get_stream_writer.return_value
        assert writer.call_count == 6

        calls = [call.args[0] for call in writer.call_args_list]
        assert calls[0] == {"type": "start"}
        assert calls[1:] == ["Employees ", "accrue ", "192 ", "hours ", "[1]."]

        # Verify citations resolved correctly
        assert result["final_response"] == "Employees accrue 192 hours [1]."
        assert len(result["citations"]) == 1
        assert result["citations"][0]["page_no"] == 32


@pytest.mark.asyncio
async def test_generator_conversational_branch_no_streaming(mock_get_stream_writer):
    """Conversational branch should still use complete(), not stream()"""
    mock_llm = MagicMock()
    mock_llm.complete = AsyncMock(return_value="I am an AI assistant.")
    
    with patch("app.graph.nodes.generator.get_llm_provider", return_value=mock_llm):
        state = {
            "query": "Hello",
            "rewritten_query": None,
            "history": [],
            "retrieved_docs": []
        }
        
        result = await generator_node(state)

        # No token deltas (complete() doesn't stream), but the start signal
        # still fires here too - the "Writing the answer..." status must
        # show up for a conversational reply as well, not just RAG answers.
        writer = mock_get_stream_writer.return_value
        assert writer.call_count == 1
        assert writer.call_args_list[0].args[0] == {"type": "start"}

        # Verify complete was called and result is correct
        mock_llm.complete.assert_called_once()
        assert result["final_response"] == "I am an AI assistant."
        assert len(result["citations"]) == 0
