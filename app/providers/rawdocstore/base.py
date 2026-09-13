from abc import ABC, abstractmethod
from pathlib import Path
from typing import AsyncIterator

class RawDocumentStore(ABC):
    @abstractmethod
    async def save(self, doc_id: str, source_path: Path) -> None: ...

    @abstractmethod
    async def exists(self, doc_id: str) -> bool: ...

    @abstractmethod
    async def open_stream(self, doc_id: str) -> AsyncIterator[bytes]:
        """Yields chunks of the file's binary content."""
        yield b"" # abstract generator

    @abstractmethod
    async def delete(self, doc_id: str) -> None: ...

    async def presigned_url(self, doc_id: str, expires_in: int = 300) -> str | None:
        """None means 'no such thing for this backend' - caller falls back
        to open_stream() and proxies bytes itself. A local disk store has
        no meaningful signed URL; an S3-backed one does, and should be
        preferred (browser fetches directly from S3, backend never
        touches the bytes)."""
        return None
