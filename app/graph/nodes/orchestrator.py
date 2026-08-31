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
# An earlier version of this prompt tried to enumerate the NO case as a list
# of examples (greetings, thanks, meta questions, ...) - that's a losing
# game, since any phrasing that doesn't happen to match a listed example
# ("let's test it") falls through to the YES-biased default instead of being
# recognized as having no real question in it at all. Replaced with a single
# generic test the model applies to the message's actual content instead of
# pattern-matching it against a checklist.
SYSTEM_PROMPT_TEMPLATE = """You are routing a user's message in a document question-answering system.

{corpus}

Decide whether answering this message requires looking up content from those documents. This is two separate judgments - keep them separate:

1. Does the message contain any request for information, facts, or an explanation at all - explicitly or implicitly? Judge this from the message's own content alone, not from whether it happens to relate to the documents. A greeting, thanks, acknowledgment, filler remark, small talk, a meta comment about the conversation itself, or a request to reformat/shorten something already said all contain no request for information, however you read them - answer NO and stop here. Do not lean either way on this judgment; decide it on what the message actually contains.

2. Only if the message does contain a request for information: does answering it well need this system's documents? Here - and only here - lean toward YES when unsure. Any question whose topic the documents above could plausibly cover, any question that sounds like general knowledge but actually concerns an organization, policy, product, or subject the documents are about, and any follow-up asking for more detail on a previous answer should all get YES - the documents are the authority on those, not your own knowledge. Answering from memory when you should have looked it up produces confident, sourceless, sometimes wrong output, which is worse than an unnecessary lookup that just gets discarded.

Respond with exactly one word: YES or NO. No punctuation, no explanation."""


async def orchestrator_node(state: GraphState) -> dict:
    query = state["rewritten_query"] or state["query"]
    system = SYSTEM_PROMPT_TEMPLATE.format(corpus=corpus_summary())

    llm = get_llm_provider()
    # temperature=0: this is a binary routing decision, not generation -
    # without it, a boundary-case message can flip between YES and NO on
    # identical calls purely from sampling (confirmed: "let's test it" gave
    # a mix of both across 5 identical calls at default temperature).
    decision = await llm.complete(query, system=system, temperature=0)

    # Anything that isn't a clear "no" retrieves. A blank response, a refusal,
    # or unexpected prose all fall through to retrieval rather than to the
    # ungrounded path - same asymmetry the prompt describes, enforced in code
    # so a malformed reply can't route to the dangerous branch.
    return {"needs_rag": not decision.strip().upper().startswith("N")}
