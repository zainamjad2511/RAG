from dataclasses import replace

from app.config import get_reranker
from app.graph.nodes.retrieve import RRF_K
from app.graph.state import GraphState

FINAL_TOP_K = 5  # how many chunks actually reach the generator, after rerank

# Blend weight for the cross-encoder score vs. the RRF score. Pure
# rerank-only ranking was observed under-scoring a table chunk with an
# exact keyword match (bge-reranker-base is a general-purpose model, not
# tuned for dense numeric tabular text) - blending in RRF prevents a
# strong sparse/dense match from being fully buried by reranker
# miscalibration, while still letting reranking dominate the common case.
RERANK_WEIGHT = 0.5


def _normalize(values: list[float]) -> list[float]:
    """Min-max normalize. Used for the cross-encoder's scores, which are
    unbounded logits with no meaningful absolute scale - only their order and
    relative spacing within one candidate set carry information."""
    if not values:
        return []
    lo, hi = min(values), max(values)
    if hi == lo:
        return [1.0 for _ in values]
    return [(v - lo) / (hi - lo) for v in values]


# The best score rrf_fuse can produce: rank 0 in both the dense and the sparse
# list, i.e. 2 * 1/(RRF_K + 0). Dividing by this instead of min-max normalizing
# keeps RRF's *absolute* meaning. Min-max here was actively misleading - it
# forced the weakest candidate in the pool to 0.0 and the strongest to 1.0
# regardless of how good either actually was, so a pool of uniformly poor
# matches produced a confident-looking 1.0, and ties collapsed everything to
# 1.0 and silently made the blend rerank-only.
_MAX_RRF_SCORE = 2.0 / RRF_K


async def rerank_node(state: GraphState) -> dict:
    query_text = state["rewritten_query"] or state["query"]
    queries = [q.strip() for q in query_text.splitlines() if q.strip()]
    if not queries:
        queries = [state["query"]]

    candidates = state["retrieved_docs"]

    # Nothing retrieved (empty/missing vector + keyword stores). The reranker
    # itself handles this, but the blending below can't - and the graph's
    # downstream behavior for zero docs is already correct: the evaluator
    # judges empty context insufficient, the loop retries, then falls back.
    if not candidates:
        return {"retrieved_docs": []}

    rrf_score_by_id = {c.id: c.score for c in candidates}
    
    # Rerank per sub-query, then merge by taking the max cross-encoder score
    reranker = get_reranker()
    best_reranked = {c.id: replace(c, score=-float('inf')) for c in candidates}
    for q in queries:
        q_reranked = reranker.rerank(q, candidates)
        for c in q_reranked:
            if c.score > best_reranked[c.id].score:
                best_reranked[c.id] = replace(c, score=c.score)

    best_list = list(best_reranked.values())
    rerank_norm = dict(zip([c.id for c in best_list], _normalize([c.score for c in best_list])))
    rrf_norm = {id_: score / _MAX_RRF_SCORE for id_, score in rrf_score_by_id.items()}

    blended = [
        replace(c, score=RERANK_WEIGHT * rerank_norm[c.id] + (1 - RERANK_WEIGHT) * rrf_norm[c.id])
        for c in best_list
    ]
    blended.sort(key=lambda c: c.score, reverse=True)
    return {"retrieved_docs": blended[:FINAL_TOP_K]}
