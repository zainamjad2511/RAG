from abc import ABC, abstractmethod


class VisionProvider(ABC):
    """Contract for any image-captioning backend.

    A separate interface from LLMProvider, not an optional image param bolted
    onto complete(): captioning is a distinct capability most text-completion
    backends (e.g. our SGLang server, which has no vision projector loaded)
    simply don't have. Used by figure_handler.py at ingestion time only -
    never on the query-answering path.
    """

    @abstractmethod
    async def caption_image(self, image: bytes, *, mime_type: str, prompt: str) -> str:
        """Return a text caption/description for the given image bytes."""
        raise NotImplementedError
