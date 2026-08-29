import re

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
#
# Both prompts end with the same no-preamble rule. A caption is embedded
# text, not a chat reply: see _strip_preamble below for why that matters.
_NO_PREAMBLE = (
    "\n\nWrite the description itself and nothing else. Do not open with a "
    "phrase like \"Based on the image provided\" or \"Here is a description\", "
    "do not address the reader, and do not comment on the task - begin "
    "directly with the content."
)

NO_TRANSCRIPT_PROMPT = (
    "Describe what this slide/figure shows, in detail. State every specific "
    "number, label, percentage, and metric visible exactly as shown - do "
    "not round, approximate, or omit any value. If a number is illegible or "
    "ambiguous, say so explicitly rather than guessing. Do not infer or "
    "calculate any figure that is not directly printed on the image."
) + _NO_PREAMBLE

WITH_TRANSCRIPT_PROMPT = (
    "Describe what this slide/figure visually shows: the type of chart or "
    "layout (e.g. bar chart, highlight cards, data table), its general "
    "topic, and how the content is organized. An exact text transcript of "
    "this figure is already available separately, so do not restate "
    "specific numbers here - focus only on the visual structure and topic."
) + _NO_PREAMBLE

# Conversational openers vision models emit by reflex. Measured on a real
# ingestion run: 53 of 66 captions (80%) began with one of these.
#
# This is not cosmetic. The caption *is* the embedded text for its chunk, so
# an identical 8-word opener on 4 out of 5 captions makes those chunks more
# similar to each other in embedding space, which is precisely backwards -
# it blunts the discrimination retrieval depends on, and spends context
# tokens at generation time saying nothing. Prompting alone doesn't fully
# stop it (models comply inconsistently), so the output is stripped too.
#
# The opener list is drawn from what was actually observed, and stays narrow
# on purpose. "This image is a black-and-white sketch" and "The image shows
# the logo for..." are real captions from the same run - descriptions that
# merely start by naming their subject - so those openings must survive.
_OPENER = r"(?:based\s+on|here\s+is|here's|sure|certainly|okay|of\s+course)"

# "Based on the image provided, here is a detailed description: <content>"
_PREAMBLE_COLON_RE = re.compile(
    rf"^\s*{_OPENER}[^\n:]{{0,200}}:\s*", re.IGNORECASE
)

# "Based on the provided image, it shows a bar chart of revenue."
# Only the leading "Based on ...," clause goes; the sentence it introduces is
# the actual content. Restricted to "based on" - a comma is far too common in
# real descriptive prose to strip on the other openers.
_PREAMBLE_COMMA_RE = re.compile(
    r"^\s*based\s+on\b[^\n,:]{0,150},\s*", re.IGNORECASE
)


def _strip_preamble(caption: str) -> str:
    """Remove a leading conversational opener, if present.

    Deliberately conservative, and never destructive: it fires only on a
    recognized opener, and if stripping would leave nothing at all the
    original is kept - losing a whole caption is far worse than keeping a
    preamble on one.
    """
    for pattern in (_PREAMBLE_COLON_RE, _PREAMBLE_COMMA_RE):
        stripped = pattern.sub("", caption, count=1).strip()
        if stripped != caption.strip():
            # Re-capitalize when the clause we removed left a mid-sentence
            # continuation ("it shows a bar chart" -> "It shows...").
            return (stripped[0].upper() + stripped[1:]) if stripped else caption.strip()

    return caption.strip()


async def generate_figure_caption(
    image: bytes,
    mime_type: str,
    *,
    has_transcript: bool = False,
    context_text: str | None = None,
) -> str:
    vision = get_vision_provider()
    prompt = WITH_TRANSCRIPT_PROMPT if has_transcript else NO_TRANSCRIPT_PROMPT
    if context_text:
        prompt += (
            "\n\nHere is the surrounding narrative text from the document for "
            f"context to help you understand the figure's topic:\n\n{context_text}"
        )
    caption = await vision.caption_image(image, mime_type=mime_type, prompt=prompt)
    return _strip_preamble(caption)
