"""Small control-flow nodes - no LLM/provider calls, just state bookkeeping
for the retry loop and the exhausted-retries fallback."""

from app.graph.state import GraphState

FALLBACK_MESSAGE = "I don't have enough relevant information in the documents to answer that confidently."


async def increment_retry_node(state: GraphState) -> dict:
    return {"retry_count": state["retry_count"] + 1}


async def fallback_node(state: GraphState) -> dict:
    return {"final_response": FALLBACK_MESSAGE}
