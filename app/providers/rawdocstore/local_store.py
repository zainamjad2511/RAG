import shutil
import anyio
from pathlib import Path
from typing import AsyncIterator

from app.providers.rawdocstore.base import RawDocumentStore

class LocalRawDocumentStore(RawDocumentStore):
    def __init__(self, base_dir: str = "data/documents"):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _get_path(self, doc_id: str) -> Path:
        return self.base_dir / doc_id / "source.pdf"

    async def save(self, doc_id: str, source_path: Path) -> None:
        target_path = self._get_path(doc_id)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        # using shutil.move since the source_path is guaranteed to be deleted 
        # anyway in the ingestion pipeline, and moving is faster than copying
        # if on the same filesystem.
        shutil.move(str(source_path), str(target_path))

    async def exists(self, doc_id: str) -> bool:
        # anyio Path exists
        return await anyio.Path(self._get_path(doc_id)).exists()

    async def open_stream(self, doc_id: str) -> AsyncIterator[bytes]:
        target_path = self._get_path(doc_id)
        async with await anyio.open_file(target_path, "rb") as f:
            while chunk := await f.read(65536):
                yield chunk

    async def delete(self, doc_id: str) -> None:
        doc_dir = self.base_dir / doc_id
        # Shutil rmtree is blocking, but it's fine for small local dirs.
        # Alternatively, use anyio but it doesn't have a direct rmtree.
        if doc_dir.exists():
            shutil.rmtree(str(doc_dir))
