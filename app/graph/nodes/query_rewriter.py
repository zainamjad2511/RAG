from app.config import get_llm_provider
from app.graph.state import GraphState

SYSTEM_PROMPT = (
    "You rewrite a user's latest question into a standalone question, using "
    "the conversation history to resolve pronouns, references, and implicit "
    "context (e.g. 'What about Tesla?' after a question about Apple revenue "
    "becomes 'What was Tesla's revenue?'). Output only the rewritten "
    "question, nothing else. If the question is already standalone, repeat "
    "it unchanged."
)

RETRY_SYSTEM_PROMPT = (
    "A previous search using the given query did not find sufficient "
    "information in the source documents. Rewrite the question with "
    "different phrasing - try broader terms, more specific terms, or "
    "alternate wording that might match the source documents better than "
    "the previous attempt did. Output only the rewritten question, nothing "
    "else."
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

    if not state["history"]:
        return {"rewritten_query": state["query"]}

    history_text = "\n".join(f"{m['role']}: {m['content']}" for m in state["history"])
    prompt = f"Conversation history:\n{history_text}\n\nLatest question: {state['query']}"
    rewritten = await llm.complete(prompt, system=SYSTEM_PROMPT)
    return {"rewritten_query": rewritten.strip()}
