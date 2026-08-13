from app.config import get_reranker
from app.graph.state import GraphState


async def rerank_node(state: GraphState) -> dict:
    query = state["rewritten_query"] or state["query"]
    reranker = get_reranker()
    reranked = reranker.rerank(query, state["retrieved_docs"])
    return {"retrieved_docs": reranked}
