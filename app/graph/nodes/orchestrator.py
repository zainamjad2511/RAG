from app.config import get_llm_provider
from app.graph.state import GraphState

SYSTEM_PROMPT = (
    "You decide whether answering a question requires looking up specific "
    "facts from the uploaded documents (policies, benefits, procedures, "
    "specific figures or numbers, etc.) versus a general/conversational "
    "message that needs no document lookup (greetings, thanks, meta "
    "questions about the assistant itself, etc.). "
    "Respond with exactly one word: YES if retrieval is needed, NO if not. "
    "No punctuation, no explanation."
)


async def orchestrator_node(state: GraphState) -> dict:
    query = state["rewritten_query"] or state["query"]
    llm = get_llm_provider()
    decision = await llm.complete(query, system=SYSTEM_PROMPT)
    return {"needs_rag": decision.strip().upper().startswith("Y")}
