from abc import ABC, abstractmethod
from typing import AsyncIterator


class LLMProvider(ABC):
    """Contract for any chat-completion backend (Qwen, OpenAI, ...).

    Business logic depends only on this interface, never on a vendor SDK
    directly - swapping providers is a config change, not a rewrite.
    """

    @abstractmethod
    async def complete(self, prompt: str, *, system: str | None = None) -> str:
        """Return a single completion for the given prompt."""
        raise NotImplementedError

    @abstractmethod
    def stream(self, prompt: str, *, system: str | None = None) -> AsyncIterator[str]:
        """Yield text deltas as they arrive. complete() stays for the five
        internal-decision nodes that never stream; this is only for the one
        node whose output faces the user."""
        raise NotImplementedError
