from abc import ABC, abstractmethod


class EmbeddingProvider(ABC):
    """Contract for any text-to-vector embedding backend."""

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts, returning one vector per input text."""
        raise NotImplementedError
