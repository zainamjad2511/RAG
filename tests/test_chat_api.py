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
        # 2. generator_node's own "starting" signal (see generator.py) -
        # real order: this always precedes any delta, since it's written
        # unconditionally at the top of generator_node before either branch.
        yield ("custom", {"type": "start"})
        # 3. Yield some deltas
        yield ("custom", "Hello")
        yield ("custom", " World")
        # 4. The node-finished event for the SAME node chat.py already
        # reported via the start signal above - must be deduplicated, not
        # turned into a second, now-stale status event.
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

    # 5 events, not 6: the start signal produces a status event, and the
    # later "generator" updates event is deduplicated away (no 6th event).
    assert len(events) == 5

    # Event 1: status (retrieve)
    assert events[0].startswith("event: status")
    data_1 = json.loads(events[0].split("data: ")[1])
    assert data_1["stage"] == "retrieve"
    assert data_1["label"] == "Searching documents..."

    # Event 2: status (generator) - from the start signal, BEFORE any delta.
    # This ordering is the whole point of the fix: the status must be
    # visible before the answer starts appearing, not after.
    assert events[1].startswith("event: status")
    data_2 = json.loads(events[1].split("data: ")[1])
    assert data_2["stage"] == "generator"
    assert data_2["label"] == "Writing the answer..."

    # Event 3: delta
    assert events[2].startswith("event: delta")

    # Event 4: delta
    assert events[3].startswith("event: delta")

    # Event 5: done - the later "generator" updates event produced no event
    # of its own (deduplicated), so this is the very next thing in the stream.
    assert events[4].startswith("event: done")
    data_5 = json.loads(events[4].split("data: ")[1])
    assert data_5["answer"] == "Hello World"
    assert data_5["citations"] == []


def test_chat_streaming_conversational_reply_still_gets_a_status(mock_graph, mock_log_store):
    """A conversational (non-RAG) reply never emits a delta - generator_node
    uses complete(), not stream(), for that branch - but it must still emit
    the start signal, so the status line doesn't just silently never appear
    for that branch."""
    async def mock_astream(state, stream_mode):
        yield ("custom", {"type": "start"})
        yield ("updates", {"generator": {"final_response": "Hi there!", "citations": []}})

    mock_graph.astream = mock_astream

    response = client.post("/chat", json={"query": "hi"})

    content = response.content.decode("utf-8")
    events = content.strip().split("\n\n")

    assert len(events) == 2
    assert events[0].startswith("event: status")
    assert json.loads(events[0].split("data: ")[1])["stage"] == "generator"
    assert events[1].startswith("event: done")


def test_chat_rejects_a_query_over_the_length_limit(mock_graph, mock_log_store):
    from app.api.chat import MAX_QUERY_LENGTH

    response = client.post("/chat", json={"query": "a" * (MAX_QUERY_LENGTH + 1)})

    assert response.status_code == 400
    assert str(MAX_QUERY_LENGTH) in response.json()["detail"]


def test_chat_accepts_a_query_at_the_length_limit(mock_graph, mock_log_store):
    from app.api.chat import MAX_QUERY_LENGTH

    async def mock_astream(state, stream_mode):
        yield ("custom", {"type": "start"})
        yield ("updates", {"generator": {"final_response": "ok", "citations": []}})

    mock_graph.astream = mock_astream

    response = client.post("/chat", json={"query": "a" * MAX_QUERY_LENGTH})

    assert response.status_code == 200


def test_chat_streaming_citations_carry_doc_id(mock_graph, mock_log_store):
    """doc_id is what lets the frontend fetch GET /documents/{doc_id}/file
    for a citation - added alongside source_filename/doc_title/page_no in
    app/api/chat.py's done payload."""
    async def mock_astream(state, stream_mode):
        yield ("custom", {"type": "start"})
        yield (
            "updates",
            {
                "generator": {
                    "final_response": "Employees accrue PTO [1].",
                    "citations": [
                        {
                            "doc_id": "handbook-abc123",
                            "source_filename": "handbook.pdf",
                            "doc_title": "Employee Handbook",
                            "page_no": 4,
                        }
                    ],
                }
            },
        )

    mock_graph.astream = mock_astream

    response = client.post("/chat", json={"query": "How much PTO do I accrue?"})

    content = response.content.decode("utf-8")
    events = content.strip().split("\n\n")
    done_data = json.loads(events[-1].split("data: ")[1])

    assert done_data["citations"] == [
        {
            "source_filename": "handbook.pdf",
            "doc_title": "Employee Handbook",
            "page_no": 4,
            "doc_id": "handbook-abc123",
            "bboxes": None,
        }
    ]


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
