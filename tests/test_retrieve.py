"""Reciprocal Rank Fusion tests.

RRF merges the dense and sparse result lists by rank position rather than raw
score, because cosine similarity and BM25 scores aren't on comparable scales.
"""

from app.graph.nodes.retrieve import RRF_K, rrf_fuse
from app.providers.vectorstore.base import RetrievedChunk


def chunk(id_: str, score: float = 0.0) -> RetrievedChunk:
    return RetrievedChunk(id=id_, text=f"text {id_}", metadata={"doc_id": "d"}, score=score)


def test_a_chunk_in_both_lists_scores_the_sum_of_its_two_ranks():
    dense = [chunk("a"), chunk("b")]
    sparse = [chunk("b"), chunk("a")]

    fused = rrf_fuse(dense, sparse, top_k=2)

    for result in fused:
        # rank 0 in one list, rank 1 in the other, for both chunks
        assert result.score == 1.0 / RRF_K + 1.0 / (RRF_K + 1)


def test_appearing_in_both_lists_beats_appearing_in_one():
    dense = [chunk("both"), chunk("dense_only")]
    sparse = [chunk("both")]

    fused = rrf_fuse(dense, sparse, top_k=2)

    assert fused[0].id == "both"


def test_results_are_deduplicated_by_id():
    dense = [chunk("a"), chunk("b")]
    sparse = [chunk("a"), chunk("b")]

    fused = rrf_fuse(dense, sparse, top_k=10)

    assert sorted(c.id for c in fused) == ["a", "b"]


def test_higher_rank_scores_higher():
    dense = [chunk("first"), chunk("second"), chunk("third")]

    fused = rrf_fuse(dense, [], top_k=3)

    assert [c.id for c in fused] == ["first", "second", "third"]
    assert fused[0].score > fused[1].score > fused[2].score


def test_top_k_truncates():
    dense = [chunk(f"c{i}") for i in range(20)]

    assert len(rrf_fuse(dense, [], top_k=5)) == 5


def test_original_scores_are_replaced_by_the_fused_score():
    """The incoming .score values are on incomparable scales; downstream
    (rerank) reads .score as the RRF score, so it must be overwritten."""
    dense = [chunk("a", score=0.99)]

    fused = rrf_fuse(dense, [], top_k=1)

    assert fused[0].score == 1.0 / RRF_K


def test_text_and_metadata_survive_fusion():
    dense = [chunk("a")]

    fused = rrf_fuse(dense, [], top_k=1)

    assert fused[0].text == "text a"
    assert fused[0].metadata == {"doc_id": "d"}


def test_two_empty_lists_fuse_to_nothing():
    assert rrf_fuse([], [], top_k=5) == []


def test_a_sparse_only_hit_still_surfaces():
    """An exact keyword match with no dense-embedding overlap is exactly the
    case hybrid retrieval exists to catch."""
    fused = rrf_fuse([], [chunk("keyword_only")], top_k=5)

    assert [c.id for c in fused] == ["keyword_only"]
