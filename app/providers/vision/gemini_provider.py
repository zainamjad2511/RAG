from google import genai
from google.genai import types

from app.providers.vision.base import VisionProvider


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
        response = await self._client.aio.models.generate_content(
            model=self._model,
            contents=[
                types.Part.from_bytes(data=image, mime_type=mime_type),
                prompt,
            ],
        )
        return response.text.strip()
