import tempfile
from pathlib import Path

import pytest

from app.providers.rawdocstore.local_store import LocalRawDocumentStore


@pytest.fixture
def store():
    with tempfile.TemporaryDirectory() as tmp:
        yield LocalRawDocumentStore(base_dir=tmp)


@pytest.fixture
def source_file():
    with tempfile.TemporaryDirectory() as srcdir:
        path = Path(srcdir) / "upload.pdf"
        path.write_bytes(b"%PDF-1.4 fake content")
        yield path


async def _collect(stream):
    chunks = b""
    async for chunk in stream:
        chunks += chunk
    return chunks


async def test_exists_is_false_before_anything_is_saved(store):
    assert not await store.exists("doc-1")


async def test_save_then_exists_and_open_stream_round_trip(store, source_file):
    await store.save("doc-1", source_file)

    assert await store.exists("doc-1")
    assert await _collect(store.open_stream("doc-1")) == b"%PDF-1.4 fake content"


async def test_save_moves_rather_than_copies_the_source_file(store, source_file):
    """The ingestion pipeline's own cleanup would otherwise delete the
    source path right after save() returns - save() must not leave the
    original data solely dependent on that not happening first."""
    await store.save("doc-1", source_file)

    assert not source_file.exists()


async def test_two_documents_do_not_collide(store, source_file):
    other_file = source_file.parent / "other.pdf"
    other_file.write_bytes(b"different content")

    await store.save("doc-1", source_file)
    await store.save("doc-2", other_file)

    assert await _collect(store.open_stream("doc-1")) == b"%PDF-1.4 fake content"
    assert await _collect(store.open_stream("doc-2")) == b"different content"


async def test_delete_removes_the_stored_file(store, source_file):
    await store.save("doc-1", source_file)
    await store.delete("doc-1")

    assert not await store.exists("doc-1")


async def test_delete_of_a_never_saved_doc_id_does_not_raise(store):
    await store.delete("never-existed")


async def test_presigned_url_is_none_for_a_local_store(store, source_file):
    """The local store has no meaningful signed URL - callers must fall
    back to open_stream() and proxy bytes themselves (see
    GET /documents/{doc_id}/file in app/api/documents.py)."""
    await store.save("doc-1", source_file)

    assert await store.presigned_url("doc-1") is None
