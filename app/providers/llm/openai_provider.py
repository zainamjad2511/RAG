from typing import AsyncIterator

from openai import AsyncOpenAI

from app.providers.llm.base import LLMProvider


class OpenAIProvider(LLMProvider):
    """Any backend that speaks the OpenAI chat-completions API contract -
    OpenAI itself, or a third-party/self-hosted server that mimics it
    (e.g. an SGLang/vLLM server exposing /v1/chat/completions)."""

    def __init__(self, api_key: str, model: str = "gpt-4o-mini", base_url: str | None = None) -> None:
        self._client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        self._model = model

    async def complete(self, prompt: str, *, system: str | None = None, temperature: float | None = None) -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        kwargs = {} if temperature is None else {"temperature": temperature}
        response = await self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            **kwargs,
        )
        return response.choices[0].message.content

    async def stream(self, prompt: str, *, system: str | None = None) -> AsyncIterator[str]:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        response = await self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            stream=True,
        )
        async for chunk in response:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content
