from abc import ABC, abstractmethod


class LLMProvider(ABC):
    """Contract for any chat-completion backend (Qwen, OpenAI, ...).

    Business logic depends only on this interface, never on a vendor SDK
    directly - swapping providers is a config change, not a rewrite.
    """

    @abstractmethod
    async def complete(self, prompt: str, *, system: str | None = None) -> str:
        """Return a single completion for the given prompt."""
        raise NotImplementedError
