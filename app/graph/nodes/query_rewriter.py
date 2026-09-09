from app.config import get_llm_provider
from app.graph.state import GraphState

SYSTEM_PROMPT = (
    "You rewrite a user's latest question into standalone queries, using "
    "the conversation history to resolve pronouns, references, and implicit "
    "context. If the question asks for multiple distinct, independent pieces of "
    "information (e.g. 'How does Topic A compare to Topic B?'), break it down "
    "into separate standalone questions and output each on a new line. Output ONLY "
    "the rewritten question(s), nothing else. If it's a single question, just output one line."
)

RETRY_SYSTEM_PROMPT = (
    "A previous search using the given query did not find sufficient "
    "information in the source documents. Rewrite the question with "
    "different phrasing - try broader terms, more specific terms, or "
    "alternate wording that might match the source documents better than "
    "the previous attempt did. If the question asks for multiple things, break it "
    "into multiple separate questions, each on a new line. Output only the "
    "rewritten question(s), nothing else."
)


async def query_rewriter_node(state: GraphState) -> dict:
    llm = get_llm_provider()

    # On a retry, the previous rewritten_query already failed to retrieve
    # enough - repeating it verbatim would just re-run the same search and
    # rely on evaluator randomness to change the outcome. Rewrite it
    # differently instead of falling through to the (identical) first-pass
    # logic below.
    if state["retry_count"] > 0:
        prompt = (
            f"Original question: {state['query']}\n"
            f"Previous search query (insufficient results): {state['rewritten_query']}"
        )
        rewritten = await llm.complete(prompt, system=RETRY_SYSTEM_PROMPT)
        return {"rewritten_query": rewritten.strip()}

    def _looks_decomposable(q: str) -> bool:
        q_lower = q.lower()
        return (
            " and " in q_lower
            or " vs " in q_lower
            or " compare " in q_lower
            or " difference " in q_lower
            or " both " in q_lower
            or q_lower.count("?") > 1
        )

    if not state["history"] and not _looks_decomposable(state["query"]):
        return {"rewritten_query": state["query"]}

    history_text = "\n".join(f"{m['role']}: {m['content']}" for m in state["history"]) if state["history"] else "None"
    prompt = f"Conversation history:\n{history_text}\n\nLatest question: {state['query']}"
    rewritten = await llm.complete(prompt, system=SYSTEM_PROMPT)
    return {"rewritten_query": rewritten.strip()}
