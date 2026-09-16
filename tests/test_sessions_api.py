import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch

from app.api.sessions import router
from app.graph.state import Message

app = FastAPI()
app.include_router(router)
client = TestClient(app)

@pytest.fixture
def mock_log_store():
    with patch("app.api.sessions.get_log_store") as mock:
        store = MagicMock()
        mock.return_value = store
        yield store


def test_list_sessions(mock_log_store):
    mock_log_store.list_sessions.return_value = [
        {"session_id": "1", "title": "What is the PTO policy?", "last_message_at": "2024-01-01T00:00:00", "message_count": 5},
        {"session_id": "2", "title": "hi there", "last_message_at": "2023-01-01T00:00:00", "message_count": 2},
    ]
    response = client.get("/sessions")
    assert response.status_code == 200
    assert len(response.json()) == 2
    assert response.json()[0]["session_id"] == "1"
    assert response.json()[0]["title"] == "What is the PTO policy?"

def test_get_session(mock_log_store):
    mock_log_store.get_history.return_value = [
        Message(role="user", content="Hi"),
        Message(role="assistant", content="Hello", citations=[{"doc_id": "123"}]),
    ]
    response = client.get("/sessions/1")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    assert data[0] == {"role": "user", "content": "Hi", "citations": None}
    assert data[1] == {"role": "assistant", "content": "Hello", "citations": [{"doc_id": "123"}]}


def test_get_session_uses_a_high_limit_not_the_query_rewriters_recency_window(mock_log_store):
    """Reopening a conversation in the UI is a different job from /chat's
    internal 10-message recency window - a long conversation must not
    silently truncate when reopened from the sidebar."""
    mock_log_store.get_history.return_value = []

    client.get("/sessions/1")

    mock_log_store.get_history.assert_called_once_with("1", limit=200)

def test_delete_session(mock_log_store):
    response = client.delete("/sessions/1")
    assert response.status_code == 200
    mock_log_store.delete_session.assert_called_once_with("1")
