from dataclasses import replace

from app.config import get_reranker
from app.graph.state import GraphState

FINAL_TOP_K = 5  # how many chunks actually reach the generator, after rerank

# Blend weight for the cross-encoder score vs. the RRF score. Pure
# rerank-only ranking was observed under-scoring a table chunk with an
# exact keyword match (bge-reranker-base is a general-purpose model, not
# tuned for dense numeric SEC-filing text) - blending in RRF prevents a
# strong sparse/dense match from being fully buried by reranker
# miscalibration, while still letting reranking dominate the common case.
RERANK_WEIGHT = 0.5


def _normalize(values: list[float]) -> list[float]:
    lo, hi = min(values), max(values)
    if hi == lo:
        return [1.0 for _ in values]
    return [(v - lo) / (hi - lo) for v in values]


async def rerank_node(state: GraphState) -> dict:
    query = state["rewritten_query"] or state["query"]
    candidates = state["retrieved_docs"]

    rrf_score_by_id = {c.id: c.score for c in candidates}
    reranked = get_reranker().rerank(query, candidates)  # .score is now the cross-encoder score

    rerank_norm = dict(zip([c.id for c in reranked], _normalize([c.score for c in reranked])))
    rrf_norm = dict(zip(rrf_score_by_id.keys(), _normalize(list(rrf_score_by_id.values()))))

    blended = [
        replace(c, score=RERANK_WEIGHT * rerank_norm[c.id] + (1 - RERANK_WEIGHT) * rrf_norm[c.id])
        for c in reranked
    ]
    blended.sort(key=lambda c: c.score, reverse=True)
    return {"retrieved_docs": blended[:FINAL_TOP_K]}
