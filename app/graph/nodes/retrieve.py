from app.config import get_embedding_provider, get_keyword_store, get_vector_store
from app.graph.state import GraphState
from app.providers.vectorstore.base import RetrievedChunk

RRF_K = 60  # standard default from the original RRF paper - dampens the
# impact of any single rank, so a #1 hit doesn't dominate a #2 hit as heavily
# as a raw score-sum would.


def rrf_fuse(
    *ranked_lists: list[RetrievedChunk], top_k: int = 5
) -> list[RetrievedChunk]:
    """Reciprocal Rank Fusion: merge multiple ranked lists by rank position, not
    raw score. Fusing by rank sidesteps incomparable scoring scales and easily
    combines results from multiple sub-queries."""
    fused_scores: dict[str, float] = {}
    chunks_by_id: dict[str, RetrievedChunk] = {}

    for ranked_list in ranked_lists:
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
    raw_query = state["rewritten_query"] or state["query"]
    queries = [q.strip() for q in raw_query.split("\n") if q.strip()]

    embedder = get_embedding_provider()
    vector_store = get_vector_store()
    keyword_store = get_keyword_store()

    all_ranked_lists = []
    
    query_vectors = embedder.embed(queries)
    for q, q_vec in zip(queries, query_vectors):
        all_ranked_lists.append(vector_store.query(q_vec, top_k=10))
        all_ranked_lists.append(keyword_store.query(q, top_k=10))

    # Fuse to a *wide* candidate pool (not the final answer set)
    fused = rrf_fuse(*all_ranked_lists, top_k=15)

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
