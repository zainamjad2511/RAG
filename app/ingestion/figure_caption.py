from app.config import get_vision_provider

# Two different jobs depending on whether a transcript is available (see
# ParsedFigure.transcript / docling_parser.py):
#
# - No transcript: this caption is the *only* information about the figure
#   the answering LLM will ever see (it has no vision), so it must be
#   precise about every visible number - there's no raw asset to swap in
#   later the way TableStore backstops table summaries.
# - Transcript present: the transcript is a more reliable numeric source
#   (presumably generated from the underlying data, not visually inferred -
#   confirmed live: a vision caption self-flagged uncertainty reading a
#   dense financial table off a slide image, misaligning a row of numbers,
#   while the accompanying transcript had the same figures stated plainly
#   as text). The caption's job shifts to visual framing - what kind of
#   chart/layout this is - rather than re-deriving numbers the transcript
#   already gives us exactly, which only adds a second, less reliable
#   source to reconcile.
NO_TRANSCRIPT_PROMPT = (
    "Describe what this slide/figure shows, in detail. State every specific "
    "number, label, percentage, and metric visible exactly as shown - do "
    "not round, approximate, or omit any value. If a number is illegible or "
    "ambiguous, say so explicitly rather than guessing. Do not infer or "
    "calculate any figure that is not directly printed on the image."
)
WITH_TRANSCRIPT_PROMPT = (
    "Describe what this slide/figure visually shows: the type of chart or "
    "layout (e.g. bar chart, highlight cards, data table), its general "
    "topic, and how the content is organized. An exact text transcript of "
    "this figure is already available separately, so do not restate "
    "specific numbers here - focus only on the visual structure and topic."
)


async def generate_figure_caption(image: bytes, mime_type: str, *, has_transcript: bool = False, context_text: str | None = None) -> str:
    vision = get_vision_provider()
    prompt = WITH_TRANSCRIPT_PROMPT if has_transcript else NO_TRANSCRIPT_PROMPT
    if context_text:
        prompt += f"\n\nHere is the surrounding narrative text from the document for context to help you understand the figure's topic:\n\n{context_text}"
    caption = await vision.caption_image(image, mime_type=mime_type, prompt=prompt)
    return caption.strip()
