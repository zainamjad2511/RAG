"""SQLiteLogStore.list_sessions() tests.

Regression coverage for a real gap: the first implementation of the
sessions API returned no `title` at all, so a conversation sidebar would
have shown nothing but raw session_id UUIDs. Title is derived from each
session's first message (always the user's opening question - add_message
writes "user" before "assistant" every turn) via a correlated subquery
over the existing `messages` table, not a separate column to keep in sync.
"""

from app.providers.logstore.sqlite_store import SQLiteLogStore, _truncate_title


def store(tmp_path) -> SQLiteLogStore:
    return SQLiteLogStore(db_path=str(tmp_path / "log.db"))


def test_title_is_the_first_message_in_the_session(tmp_path):
    s = store(tmp_path)
    s.add_message("a", "user", "What is the PTO policy?")
    s.add_message("a", "assistant", "It depends on tenure.")

    sessions = s.list_sessions()

    assert sessions[0]["title"] == "What is the PTO policy?"


def test_title_is_the_first_message_even_after_several_turns(tmp_path):
    """A later, unrelated question must not overwrite the title - it's
    always the conversation's opening question, not its latest one."""
    s = store(tmp_path)
    s.add_message("a", "user", "What is the PTO policy?")
    s.add_message("a", "assistant", "It depends on tenure.")
    s.add_message("a", "user", "What about dental?")
    s.add_message("a", "assistant", "Also tenure-based.")

    sessions = s.list_sessions()

    assert sessions[0]["title"] == "What is the PTO policy?"
    assert sessions[0]["message_count"] == 4


def test_sessions_are_ordered_most_recent_first(tmp_path):
    s = store(tmp_path)
    s.add_message("older", "user", "first conversation")
    s.add_message("newer", "user", "second conversation")

    sessions = s.list_sessions()

    assert [sess["session_id"] for sess in sessions] == ["newer", "older"]


def test_a_session_with_no_messages_does_not_appear(tmp_path):
    s = store(tmp_path)
    s.add_message("a", "user", "hello")

    sessions = s.list_sessions()

    assert len(sessions) == 1


def test_no_sessions_returns_an_empty_list(tmp_path):
    assert store(tmp_path).list_sessions() == []


def test_deleted_session_is_gone_from_the_list(tmp_path):
    s = store(tmp_path)
    s.add_message("a", "user", "hello")

    s.delete_session("a")

    assert s.list_sessions() == []


# --- title truncation -----------------------------------------------------


def test_short_title_is_unchanged():
    assert _truncate_title("hi") == "hi"


def test_long_title_is_truncated_with_ellipsis():
    long_question = "w" * 80

    title = _truncate_title(long_question)

    assert len(title) <= 53  # 50 + "..."
    assert title.endswith("...")


def test_title_whitespace_and_newlines_are_collapsed():
    assert _truncate_title("What is\nthe   PTO policy?") == "What is the PTO policy?"


def test_missing_title_falls_back_to_a_placeholder():
    assert _truncate_title(None) == "New conversation"


def test_empty_string_title_falls_back_to_a_placeholder():
    assert _truncate_title("") == "New conversation"


def test_sqlite_round_trip_for_citations(tmp_path):
    s = store(tmp_path)
    citations = [{"doc_id": "123", "doc": "test", "page": 1}]
    s.add_message("a", "assistant", "Answer with citation", citations=citations)
    
    history = s.get_history("a")
    assert len(history) == 1
    assert history[0]["content"] == "Answer with citation"
    assert history[0].get("citations") == citations


def test_migration_idempotency_for_citations(tmp_path):
    db_path = str(tmp_path / "log.db")
    SQLiteLogStore(db_path=db_path)
    SQLiteLogStore(db_path=db_path)
