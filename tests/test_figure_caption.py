"""Caption post-processing tests.

Vision models open with conversational filler by reflex - 53 of 66 captions
in a real ingestion run began with "Based on the image provided...". Because
a caption *is* the embedded text for its chunk, an identical opener across
most captions pulls those chunks together in embedding space and blunts the
discrimination retrieval depends on. The prompt asks for no preamble; this
strips what comes back anyway.
"""

import pytest

from app.ingestion.figure_caption import (
    NO_TRANSCRIPT_PROMPT,
    WITH_TRANSCRIPT_PROMPT,
    _strip_preamble,
)

# Verbatim opener shapes from a real run.
REAL_PREAMBLES = [
    "Based on the image provided, here is a detailed description:\n\n* **Text/Logo:** The word VALVE.",
    "Based on the image and the surrounding text, here is a description of the figure:\n\nThree toddlers.",
    "Based on the provided image and context, here is the description: A timeline of milestones.",
    "Based on the provided image, here is a detailed description: A bar chart.",
    "Based on the image provided (which appears rotated 90 degrees), here is a description: Org charts.",
    "Based on the image provided, there is a description: A pie chart.",
]

# Real captions that merely start by naming their subject - these are content,
# and stripping any of them would destroy information.
REAL_CONTENT = [
    'The image displays the word "VALVE" enclosed inside a rectangular box.',
    "This image is a black-and-white, hand-drawn illustration depicting a kitchen.",
    "The image shows the logo for the company.",
    "This image displays a detailed, chronological timeline of milestones.",
    "The figure shows a light green, patterned card with a white border.",
    "A bar chart, shown in blue, comparing revenue by region.",
]


@pytest.mark.parametrize("caption", REAL_PREAMBLES)
def test_real_preambles_are_stripped(caption):
    assert not _strip_preamble(caption).lower().startswith("based on")


@pytest.mark.parametrize("caption", REAL_CONTENT)
def test_real_content_openings_are_preserved(caption):
    assert _strip_preamble(caption) == caption


def test_content_after_a_colon_preamble_survives_intact():
    caption = "Based on the image provided, here is a detailed description: A pie chart with four segments."

    assert _strip_preamble(caption) == "A pie chart with four segments."


def test_comma_form_keeps_the_sentence_it_introduced():
    """"Based on the provided image, it shows X" - only the leading clause is
    filler; the sentence after it is the actual description."""
    assert _strip_preamble("Based on the provided image, it shows a bar chart.") == "It shows a bar chart."


def test_an_opener_ending_in_punctuation_is_handled():
    assert _strip_preamble("Sure! Here is the description: A flowchart.") == "A flowchart."


@pytest.mark.parametrize("caption", ["", "   ", "\n\n"])
def test_blank_input_does_not_raise(caption):
    assert _strip_preamble(caption) == ""


def test_a_caption_that_is_only_a_preamble_is_kept_rather_than_emptied():
    """Losing a whole caption is far worse than keeping filler on one."""
    assert _strip_preamble("Based on the image provided, here is a description:") != ""


def test_only_the_first_preamble_is_removed():
    """A second occurrence deeper in the text is describing content, not
    framing the reply."""
    caption = "Based on the image, here is a description: A slide. Here is more: detail."

    assert _strip_preamble(caption) == "A slide. Here is more: detail."


def test_result_is_whitespace_trimmed():
    assert _strip_preamble("   A clean caption.   ") == "A clean caption."


def test_multiline_content_is_preserved():
    caption = "Based on the image, here is a description:\n\n* First point\n* Second point"

    assert _strip_preamble(caption) == "* First point\n* Second point"


# --- the prompts themselves ---------------------------------------------


@pytest.mark.parametrize("prompt", [NO_TRANSCRIPT_PROMPT, WITH_TRANSCRIPT_PROMPT])
def test_both_prompts_ask_for_no_preamble(prompt):
    assert "Based on the image provided" in prompt
    assert "begin directly with the content" in prompt


def test_no_transcript_prompt_still_demands_exact_numbers():
    """This caption is the only view of the figure the answering LLM gets."""
    assert "exactly as shown" in NO_TRANSCRIPT_PROMPT
    assert "do not round" in NO_TRANSCRIPT_PROMPT.lower()


def test_with_transcript_prompt_still_defers_numbers_to_the_transcript():
    assert "do not restate" in WITH_TRANSCRIPT_PROMPT.lower()
