import asyncio

from google import genai
from google.genai import types

from app.providers.vision.base import VisionProvider

_REQUEST_TIMEOUT_S = 45
_MAX_ATTEMPTS = 3
_BACKOFF_BASE_S = 2


class GeminiProvider(VisionProvider):
    """Vision captioning via the Gemini API. Used because the project's main
    LLM (a friend's SGLang server) has no multimodal projector loaded -
    confirmed live: it returns a 500 ("image input is not supported - hint:
    you may need to provide the mmproj") on any image payload. Gemini's
    free tier supports image input on gemini-3.5-flash-lite at no cost,
    which is more than sufficient for captioning a few dozen figures once
    at ingestion time (not a per-query cost)."""

    def __init__(self, api_key: str, model: str = "gemini-3.5-flash-lite") -> None:
        self._client = genai.Client(api_key=api_key)
        self._model = model

    async def caption_image(self, image: bytes, *, mime_type: str, prompt: str) -> str:
        # A bare, un-timed-out call here can hang indefinitely - confirmed
        # live: a single figure-caption call sat on an established but
        # silent connection for nearly two hours with zero progress, no
        # error, and no way to detect it short of noticing CPU usage had
        # gone idle. wait_for turns a silent hang into a fast, retryable
        # failure instead. Bounded retries also cover the other resilience
        # gap this project already hit once (a transient 503 mid-batch).
        last_error: Exception | None = None
        for attempt in range(_MAX_ATTEMPTS):
            try:
                response = await asyncio.wait_for(
                    self._client.aio.models.generate_content(
                        model=self._model,
                        contents=[
                            types.Part.from_bytes(data=image, mime_type=mime_type),
                            prompt,
                        ],
                    ),
                    timeout=_REQUEST_TIMEOUT_S,
                )
                return response.text.strip()
            except Exception as e:
                last_error = e
                if attempt < _MAX_ATTEMPTS - 1:
                    await asyncio.sleep(_BACKOFF_BASE_S * (2**attempt))
        assert last_error is not None  # loop always assigns before falling through
        raise last_error
