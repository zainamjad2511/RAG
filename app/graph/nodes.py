from app.config import get_llm_provider
from app.graph.state import GraphState

REWRITER_SYSTEM_PROMPT = (
    "You rewrite a user's latest question into a standalone question, using "
    "the conversation history to resolve pronouns, references, and implicit "
    "context (e.g. 'What about Tesla?' after a question about Apple revenue "
    "becomes 'What was Tesla's revenue?'). Output only the rewritten "
    "question, nothing else. If the question is already standalone, repeat "
    "it unchanged."
)


async def query_rewriter_node(state: GraphState) -> dict:
    if not state["history"]:
        return {"rewritten_query": state["query"]}

    history_text = "\n".join(f"{m['role']}: {m['content']}" for m in state["history"])
    prompt = f"Conversation history:\n{history_text}\n\nLatest question: {state['query']}"

    llm = get_llm_provider()
    rewritten = await llm.complete(prompt, system=REWRITER_SYSTEM_PROMPT)
    return {"rewritten_query": rewritten.strip()}
