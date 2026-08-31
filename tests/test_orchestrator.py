"""Orchestrator routing tests.

The two outcomes are not symmetric. A wrong YES costs one discarded retrieval
pass. A wrong NO means the question never reaches the documents: the generator
answers from pretrained knowledge, with no excerpts and so no citations, and
nothing downstream can catch it. These tests pin that asymmetry in the code
path, independent of how any given model happens to answer the prompt.
"""

import pytest

from app.graph.nodes import orchestrator as orch_mod
from app.graph.nodes.orchestrator import SYSTEM_PROMPT_TEMPLATE, orchestrator_node


class StubLLM:
    def __init__(self, reply: str):
        self.reply = reply
        self.system = None
        self.prompt = None

    async def complete(self, prompt, system=None, temperature=None):
        self.prompt, self.system = prompt, system
        return self.reply


def install(monkeypatch, reply: str, corpus="The document library contains 1 document(s):\n- \"Handbook\""):
    llm = StubLLM(reply)
    monkeypatch.setattr(orch_mod, "get_llm_provider", lambda: llm)
    monkeypatch.setattr(orch_mod, "corpus_summary", lambda: corpus)
    return llm


def state(query="a question"):
    return {"query": query, "rewritten_query": None}


# --- the decision -------------------------------------------------------


@pytest.mark.parametrize("reply", ["YES", "yes", " Yes ", "YES.", "Yes, retrieval is needed"])
async def test_yes_routes_to_retrieval(monkeypatch, reply):
    install(monkeypatch, reply)

    assert (await orchestrator_node(state()))["needs_rag"] is True


@pytest.mark.parametrize("reply", ["NO", "no", " No ", "NO.", "No, this is small talk"])
async def test_no_skips_retrieval(monkeypatch, reply):
    install(monkeypatch, reply)

    assert (await orchestrator_node(state()))["needs_rag"] is False


# --- anything unclear must retrieve, never fall through to the safe-looking
#     but ungrounded branch ------------------------------------------------


@pytest.mark.parametrize(
    "reply",
    [
        "",
        "   ",
        "\n",
        "I'm not sure",
        "Maybe?",
        "It depends on the question",
        "YES or NO",
        "Retrieval",
        "1",
        "As an AI language model, I cannot determine that",
    ],
)
async def test_malformed_replies_default_to_retrieval(monkeypatch, reply):
    """The old code asked startswith("Y"), so every one of these silently
    routed to the ungrounded path. They now route to retrieval, whose worst
    case is a wasted search."""
    install(monkeypatch, reply)

    assert (await orchestrator_node(state()))["needs_rag"] is True


# --- corpus context reaches the model -----------------------------------


async def test_the_document_list_is_in_the_system_prompt(monkeypatch):
    llm = install(monkeypatch, "YES", corpus='The document library contains 1 document(s):\n- "Valve Employee Handbook"')

    await orchestrator_node(state())

    assert "Valve Employee Handbook" in llm.system


async def test_the_rewritten_query_is_preferred_when_present(monkeypatch):
    llm = install(monkeypatch, "YES")

    await orchestrator_node({"query": "what about that?", "rewritten_query": "what is the PTO policy?"})

    assert llm.prompt == "what is the PTO policy?"


async def test_the_original_query_is_used_when_there_is_no_rewrite(monkeypatch):
    llm = install(monkeypatch, "YES")

    await orchestrator_node({"query": "what is the PTO policy?", "rewritten_query": None})

    assert llm.prompt == "what is the PTO policy?"


# --- the prompt states the asymmetry ------------------------------------


def test_prompt_tells_the_model_to_break_ties_toward_retrieval():
    prompt = SYSTEM_PROMPT_TEMPLATE.format(corpus="")

    assert "lean toward YES when unsure" in prompt


def test_prompt_warns_against_answering_from_memory():
    prompt = SYSTEM_PROMPT_TEMPLATE.format(corpus="")

    assert "confident, sourceless" in prompt


def test_prompt_covers_questions_that_sound_like_general_knowledge():
    """The exact failure mode observed: narrative questions about an
    organization the documents describe were treated as general knowledge."""
    prompt = SYSTEM_PROMPT_TEMPLATE.format(corpus="")

    assert "sounds like general knowledge" in prompt
