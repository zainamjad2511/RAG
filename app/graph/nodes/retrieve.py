from app.config import get_embedding_provider, get_keyword_store, get_vector_store
from app.graph.state import GraphState
from app.providers.vectorstore.base import RetrievedChunk

RRF_K = 60  # standard default from the original RRF paper - dampens the
# impact of any single rank, so a #1 hit doesn't dominate a #2 hit as heavily
# as a raw score-sum would.


def rrf_fuse(
    dense: list[RetrievedChunk], sparse: list[RetrievedChunk], top_k: int = 5
) -> list[RetrievedChunk]:
    """Reciprocal Rank Fusion: merge two ranked lists by rank position, not
    raw score - dense (cosine) and sparse (BM25) scores aren't on comparable
    scales, so fusing by rank sidesteps that entirely."""
    fused_scores: dict[str, float] = {}
    chunks_by_id: dict[str, RetrievedChunk] = {}

    for ranked_list in (dense, sparse):
        for rank, chunk in enumerate(ranked_list):
            fused_scores[chunk.id] = fused_scores.get(chunk.id, 0.0) + 1.0 / (RRF_K + rank)
            chunks_by_id.setdefault(chunk.id, chunk)

    ranked_ids = sorted(fused_scores, key=lambda id_: fused_scores[id_], reverse=True)
    return [
        RetrievedChunk(
            id=chunks_by_id[id_].id,
            text=chunks_by_id[id_].text,
            metadata=chunks_by_id[id_].metadata,
            score=fused_scores[id_],
        )
        for id_ in ranked_ids[:top_k]
    ]


async def retrieve_node(state: GraphState) -> dict:
    query = state["rewritten_query"] or state["query"]

    embedder = get_embedding_provider()
    vector_store = get_vector_store()
    keyword_store = get_keyword_store()

    query_vector = embedder.embed([query])[0]
    dense_results = vector_store.query(query_vector, top_k=10)
    sparse_results = keyword_store.query(query, top_k=10)

    # Fuse to a *wide* candidate pool (not the final answer set) - a chunk
    # that only ranks in one of the two lists (e.g. an exact BM25 term match
    # with no dense-embedding overlap) can lose the RRF race against chunks
    # double-counted from both lists, even when it's the actually-correct
    # answer. Reranking downstream is what should make the precise final
    # cut, using real relevance instead of rank-position math.
    fused = rrf_fuse(dense_results, sparse_results, top_k=15)

    final_chunks: list[RetrievedChunk] = []
    seen_parent_ids: set[str] = set()

    for chunk in fused:
        parent_id = chunk.metadata.get("parent_section_id")
        if parent_id and parent_id not in seen_parent_ids:
            seen_parent_ids.add(parent_id)
            # Fetch all siblings to reconstruct the full section
            siblings = vector_store.get_by_metadata("parent_section_id", parent_id)
            if siblings:
                siblings.sort(key=lambda s: s.metadata.get("chunk_index", 0))
                stitched_text = "\n\n".join(s.text for s in siblings)
                final_chunks.append(
                    RetrievedChunk(
                        id=f"section-{parent_id}",
                        text=stitched_text,
                        metadata={**chunk.metadata, "is_stitched_parent": True},
                        score=chunk.score,
                    )
                )
            else:
                final_chunks.append(chunk)
        elif not parent_id:
            final_chunks.append(chunk)
        # If parent_id is already seen, this chunk is subsumed by the stitched parent, so skip.

    return {"retrieved_docs": final_chunks}
