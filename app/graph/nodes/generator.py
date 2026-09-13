import re

from langgraph.config import get_stream_writer

from app.config import get_llm_provider
from app.graph.context import build_context
from app.graph.state import GraphState

RAG_SYSTEM_PROMPT = (
    "You answer questions about uploaded documents using only the provided "
    "excerpts and conversation history. If the excerpts don't contain the "
    "answer, say so instead of guessing - never invent numbers or facts.\n\n"
    "Each excerpt is numbered like [1], [2]. When your answer relies on a "
    "specific excerpt, cite it inline with its number in brackets, e.g. "
    "\"employees accrue 0.0923 hours per hour worked [2].\" Only use numbers "
    "that actually appear on an excerpt above - never invent a citation "
    "number, and never state a source filename or page number yourself, "
    "just the bracketed number.\n\n"
    "State the answer directly - do not narrate your process (e.g. \"To "
    "find X, we need to...\", \"Let's calculate...\", \"First, I'll...\"). "
    "If a calculation is needed, show at most one line of formula and result "
    "(e.g. \"($85.2B / $383.3B) x 100 = 22.2%\"), not a step-by-step "
    "derivation."
)

# Reached only when the orchestrator judged the message to be small talk, so
# there are no excerpts here at all. The closing instruction is a backstop for
# when that judgement was wrong: without it, a mis-routed real question gets
# answered from the model's pretrained knowledge and presented with the same
# confidence as a grounded answer, but with no citations - the single worst
# output this system can produce. Better to ask the user to re-ask than to
# invent something about a document we actually hold.
CONVERSATIONAL_SYSTEM_PROMPT = (
    "You are a helpful assistant for a document Q&A tool. Respond naturally "
    "to the user's message using the conversation history for context - this "
    "message was judged to be conversational rather than a question about the "
    "documents.\n\n"
    "If that judgement looks wrong and the user is in fact asking about the "
    "content of a document, do not answer from your own knowledge. Say you "
    "need to look it up and ask them to rephrase the question. Never state "
    "facts about an organization, policy, product, or document as though you "
    "had retrieved them - you have retrieved nothing here."
)

# Matches citation markers the model was asked to emit, e.g. "[2]" or "[1,3]".
_CITATION_RE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


def _build_prompt(state: GraphState) -> tuple[str, list[dict]]:
    query_text = state["rewritten_query"] or state["query"]
    history_text = "\n".join(f"{m['role']}: {m['content']}" for m in state["history"])
    history_block = f"Conversation history:\n{history_text}\n\n" if history_text else ""

    lines = [q.strip() for q in query_text.splitlines() if q.strip()]
    if len(lines) > 1:
        question_block = f"Original question: {state['query']}\nThis question has been decomposed into these sub-questions to address:\n"
        for i, line in enumerate(lines):
            question_block += f"{i+1}. {line}\n"
    else:
        question_block = f"Original question: {state['query']}\nQuestion: {query_text}"

    if state["retrieved_docs"]:
        context, sources = build_context(state["retrieved_docs"])
        prompt = (
            f"{history_block}Numbered document excerpts:\n{context}\n\n"
            f"{question_block}"
        )
        return prompt, sources

    return f"{history_block}Message: {query_text}", []


def _resolve_citations(response: str, sources: list[dict]) -> list[dict]:
    """Extract [N] markers from the model's own response text and resolve
    them against `sources` - never the other way around. A number outside
    1..len(sources) is silently dropped rather than guessed at, the same
    "never invent an id" rule reference_linker.py already follows.
    Deduplicated by (source_filename, page_no), not by raw index, so the
    same source cited from two different excerpts only appears once."""
    by_index = {s["index"]: s for s in sources}
    seen: set[tuple] = set()
    citations: list[dict] = []
    for match in _CITATION_RE.findall(response):
        for num_str in match.split(","):
            source = by_index.get(int(num_str.strip()))
            if source is None:
                continue
            key = (source["source_filename"], source["page_no"])
            if key in seen:
                continue
            seen.add(key)
            citations.append(source)
    return citations


async def generator_node(state: GraphState) -> dict:
    llm = get_llm_provider()

    # Pushed before either branch starts, not after. LangGraph's "updates"
    # stream only reports a node as finished once it returns - if the
    # generator's own status label waited for that, it would arrive *after*
    # every answer token had already streamed and rendered (confirmed live:
    # "Writing the answer..." was flashing on screen just before the answer
    # was already fully visible). A dict is the signal chat.py distinguishes
    # from a plain-string token delta on the same writer.
    writer = get_stream_writer()
    writer({"type": "start"})

    if state["retrieved_docs"]:
        system = RAG_SYSTEM_PROMPT
        prompt, sources = _build_prompt(state)
        
        if state.get("reasoning_output"):
            prompt += f"\n\nHere is a calculation based on the tables in the excerpts. You must use this result to inform your final answer:\n{state['reasoning_output']}"

        chunks = []
        async for chunk in llm.stream(prompt, system=system):
            if chunk:
                writer(chunk)
                chunks.append(chunk)
        response = "".join(chunks).strip()
    else:
        system = CONVERSATIONAL_SYSTEM_PROMPT
        prompt, sources = _build_prompt(state)
        response = await llm.complete(prompt, system=system)
        response = response.strip()

    return {"final_response": response, "citations": _resolve_citations(response, sources)}
