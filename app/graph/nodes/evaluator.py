from app.config import get_llm_provider
from app.graph.context import build_context
from app.graph.state import GraphState

SYSTEM_PROMPT = (
    "You judge whether the given document excerpts contain enough "
    "information to answer the question - both the original question and "
    "its rewritten/standalone form are given for context. "
    "Respond with exactly one word: YES if the excerpts are sufficient, NO "
    "if they are not. No punctuation, no explanation."
)


async def evaluator_node(state: GraphState) -> dict:
    docs_text, _sources = build_context(state["retrieved_docs"])
    prompt = (
        f"Original question: {state['query']}\n"
        f"Rewritten question: {state['rewritten_query']}\n\n"
        f"Document excerpts:\n{docs_text}"
    )

    llm = get_llm_provider()
    decision = await llm.complete(prompt, system=SYSTEM_PROMPT)
    return {"docs_sufficient": decision.strip().upper().startswith("Y")}
