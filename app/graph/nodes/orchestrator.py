from app.config import get_llm_provider
from app.graph.corpus import corpus_summary
from app.graph.state import GraphState

# This decision is deliberately lopsided, and the prompt says so explicitly.
#
# The two mistakes are not equally bad. A wrong YES costs one retrieval pass
# (~a second) and is then caught downstream - the evaluator sees irrelevant
# excerpts and the answer is unaffected. A wrong NO means the question never
# touches the documents at all: the generator answers from the model's own
# pretrained knowledge, with no excerpts and therefore no citations, and
# nothing downstream can catch it. Measured on the previous symmetric prompt,
# "What is the deal with the desks at Valve?" took the NO path 4 times out of
# 5 and produced confident invented detail about a handbook that was sitting
# in the index the whole time.
#
# So: NO is reserved for messages that aren't requests for information at
# all, and the model is told to break ties toward YES.
SYSTEM_PROMPT_TEMPLATE = """You are routing a user's message in a document question-answering system.

{corpus}

Decide whether answering this message requires looking up content from those documents.

Answer NO only when the message is not a request for information at all:
- greetings, thanks, apologies, or other small talk ("hi", "thanks, that helped")
- meta questions about you, the assistant itself ("what can you do?", "who are you?")
- a request to reformat, shorten, or explain something you already said

Answer YES for anything else, including:
- any question about a topic the documents above could plausibly cover
- questions that sound like general knowledge but concern an organization, policy, product, or subject the documents are about - the documents are the authority on those, not your own knowledge
- follow-up questions that ask for more detail on a previous answer
- questions you think you already know the answer to

These two mistakes are not equally costly. Answering YES unnecessarily just runs a search that gets discarded. Answering NO wrongly means you answer from memory with no sources, which is the worst outcome this system can produce. When the choice is not obvious, answer YES.

Respond with exactly one word: YES or NO. No punctuation, no explanation."""


async def orchestrator_node(state: GraphState) -> dict:
    query = state["rewritten_query"] or state["query"]
    system = SYSTEM_PROMPT_TEMPLATE.format(corpus=corpus_summary())

    llm = get_llm_provider()
    decision = await llm.complete(query, system=system)

    # Anything that isn't a clear "no" retrieves. A blank response, a refusal,
    # or unexpected prose all fall through to retrieval rather than to the
    # ungrounded path - same asymmetry the prompt describes, enforced in code
    # so a malformed reply can't route to the dangerous branch.
    return {"needs_rag": not decision.strip().upper().startswith("N")}
