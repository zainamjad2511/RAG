import json
import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, MagicMock, patch

from app.main import app

client = TestClient(app)

@pytest.fixture
def mock_graph():
    with patch("app.api.chat.get_compiled_graph") as mock_get_graph:
        graph = AsyncMock()
        mock_get_graph.return_value = graph
        yield graph


@pytest.fixture
def mock_log_store():
    with patch("app.api.chat.get_log_store") as mock_get_store:
        store = MagicMock()
        store.get_history.return_value = []
        mock_get_store.return_value = store
        yield store


def test_chat_streaming(mock_graph, mock_log_store):
    async def mock_astream(state, stream_mode):
        # 1. Yield a status update
        yield ("updates", {"retrieve": {"retrieved_docs": [1]}})
        # 2. Yield some deltas
        yield ("custom", "Hello")
        yield ("custom", " World")
        # 3. Yield the final status
        yield ("updates", {"generator": {"final_response": "Hello World", "citations": []}})

    mock_graph.astream = mock_astream

    response = client.post(
        "/chat",
        json={"query": "Test"}
    )
    
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/event-stream; charset=utf-8"
    
    content = response.content.decode("utf-8")
    events = content.strip().split("\n\n")
    
    assert len(events) == 5
    
    # Event 1: status
    assert events[0].startswith("event: status")
    data_1 = json.loads(events[0].split("data: ")[1])
    assert data_1["stage"] == "retrieve"
    assert data_1["label"] == "Searching documents..."
    
    # Event 2: delta
    assert events[1].startswith("event: delta")
    
    # Event 3: delta
    assert events[2].startswith("event: delta")
    
    # Event 4: status
    assert events[3].startswith("event: status")
    data_4 = json.loads(events[3].split("data: ")[1])
    assert data_4["stage"] == "generator"
    
    # Event 5: done
    assert events[4].startswith("event: done")
    data_5 = json.loads(events[4].split("data: ")[1])
    assert data_5["answer"] == "Hello World"
    assert data_5["citations"] == []


def test_chat_error(mock_graph, mock_log_store):
    async def mock_astream_error(state, stream_mode):
        raise Exception("Graph failure")
        yield  # make it a generator

    mock_graph.astream = mock_astream_error

    response = client.post(
        "/chat",
        json={"query": "Test"}
    )
    
    assert response.status_code == 200
    content = response.content.decode("utf-8")
    
    assert "event: error" in content
    assert "Graph failure" in content
