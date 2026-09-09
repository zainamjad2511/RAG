from app.config import get_llm_provider
from app.graph.context import build_context
from app.graph.state import GraphState

SYSTEM_PROMPT = (
    "You judge whether the given document excerpts contain enough "
    "information to answer the question - both the original question and "
    "its rewritten/standalone form are given for context. "
    "If the rewritten question consists of multiple separate sub-questions (one per line), "
    "the excerpts must contain enough information to answer ALL of them. "
    "The excerpts count as sufficient even if they don't restate the "
    "question's exact wording - e.g. a table with tenure brackets like "
    "\"more than 1 but fewer than 5 years of service\" is sufficient to "
    "answer a question about a specific number of years (3 years) that "
    "falls inside that bracket; a number can be looked up or computed from "
    "the excerpts, not just quoted verbatim. "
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
    # temperature=0: same reasoning as orchestrator_node - this is a binary
    # sufficiency judgment, not generation, so it should be deterministic.
    decision = await llm.complete(prompt, system=SYSTEM_PROMPT, temperature=0)
    return {"docs_sufficient": decision.strip().upper().startswith("Y")}
