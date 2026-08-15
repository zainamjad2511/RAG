from app.config import get_llm_provider
from app.graph.context import build_context
from app.graph.state import GraphState

RAG_SYSTEM_PROMPT = (
    "You answer questions about SEC filings using only the provided document "
    "excerpts and conversation history. If the excerpts don't contain the "
    "answer, say so instead of guessing - never invent numbers or facts."
)

CONVERSATIONAL_SYSTEM_PROMPT = (
    "You are a helpful assistant for a SEC filings Q&A tool. Respond "
    "naturally to the user's message using the conversation history for "
    "context. This message doesn't require document lookup."
)


def _build_prompt(state: GraphState) -> str:
    query = state["rewritten_query"] or state["query"]
    history_text = "\n".join(f"{m['role']}: {m['content']}" for m in state["history"])
    history_block = f"Conversation history:\n{history_text}\n\n" if history_text else ""

    if state["retrieved_docs"]:
        context = build_context(state["retrieved_docs"])
        return (
            f"{history_block}Context from SEC filings:\n{context}\n\n"
            f"Original question: {state['query']}\n"
            f"Question: {query}"
        )

    return f"{history_block}Message: {query}"


async def generator_node(state: GraphState) -> dict:
    system = RAG_SYSTEM_PROMPT if state["retrieved_docs"] else CONVERSATIONAL_SYSTEM_PROMPT
    prompt = _build_prompt(state)

    llm = get_llm_provider()
    response = await llm.complete(prompt, system=system)
    return {"final_response": response.strip()}
