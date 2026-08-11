from sentence_transformers import SentenceTransformer

from app.providers.embeddings.base import EmbeddingProvider


class BGELocalEmbedder(EmbeddingProvider):
    """Local, CPU-friendly embedder using BAAI/bge-small-en-v1.5."""

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5") -> None:
        self._model = SentenceTransformer(model_name)

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = self._model.encode(texts, normalize_embeddings=True)
        return vectors.tolist()
