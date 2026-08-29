"""Rerank node tests.

No real cross-encoder is loaded here. `rerank_node` calls `get_reranker()` at
call time (the factory is lru_cached in app.config), so monkeypatching the name
as imported into the node module swaps in a stub without touching the model.
"""

import pytest

from app.graph.nodes import rerank as rerank_mod
from app.graph.nodes.rerank import FINAL_TOP_K, RERANK_WEIGHT, _MAX_RRF_SCORE, _normalize, rerank_node
from app.providers.vectorstore.base import RetrievedChunk


class StubReranker:
    """Assigns cross-encoder scores from a caller-supplied map, then sorts -
    same contract as BGEReranker.rerank."""

    def __init__(self, scores_by_id: dict[str, float]):
        self._scores = scores_by_id

    def rerank(self, query, chunks):
        from dataclasses import replace

        rescored = [replace(c, score=self._scores[c.id]) for c in chunks]
        return sorted(rescored, key=lambda c: c.score, reverse=True)


def chunk(id_: str, score: float) -> RetrievedChunk:
    return RetrievedChunk(id=id_, text=f"text of {id_}", metadata={}, score=score)


def state(docs: list[RetrievedChunk]) -> dict:
    return {"query": "q", "rewritten_query": "q", "retrieved_docs": docs}


# --- regression: the empty-candidate crash ------------------------------


async def test_empty_candidates_returns_empty_without_crashing(monkeypatch):
    """An empty or missing vector/keyword store yields zero candidates. This
    used to raise ValueError from min() inside _normalize and kill the graph
    before the evaluator could route to the fallback message."""
    monkeypatch.setattr(rerank_mod, "get_reranker", lambda: StubReranker({}))

    assert await rerank_node(state([])) == {"retrieved_docs": []}


def test_normalize_handles_the_empty_list():
    assert _normalize([]) == []


# --- normalization behavior ---------------------------------------------


def test_normalize_maps_to_unit_range():
    assert _normalize([2.0, 4.0, 6.0]) == [0.0, 0.5, 1.0]


def test_normalize_treats_all_equal_scores_as_top():
    assert _normalize([3.0, 3.0, 3.0]) == [1.0, 1.0, 1.0]


async def test_rrf_side_keeps_its_absolute_scale(monkeypatch):
    """RRF is divided by its theoretical max, not min-max normalized. Min-max
    forced the pool's weakest candidate to 0.0 and its strongest to 1.0 no
    matter how good either was - so a pool of uniformly poor matches produced
    a confident-looking 1.0. Here two equally-weak candidates must both stay
    near the bottom of the RRF scale rather than one being promoted to 1.0."""
    weak = 1.0 / 60 * 0.02  # far below _MAX_RRF_SCORE
    docs = [chunk("a", weak), chunk("b", weak * 0.9)]
    monkeypatch.setattr(rerank_mod, "get_reranker", lambda: StubReranker({"a": 1.0, "b": 0.0}))

    result = await rerank_node(state(docs))

    # With min-max, "a" would get the full 0.5 RRF contribution. Its true
    # contribution is a small fraction of that.
    rrf_contribution = result["retrieved_docs"][0].score - RERANK_WEIGHT * 1.0
    assert rrf_contribution < 0.01


def test_max_rrf_score_matches_rank_zero_in_both_lists():
    from app.graph.nodes.retrieve import RRF_K

    assert _MAX_RRF_SCORE == pytest.approx(2.0 * (1.0 / (RRF_K + 0)))


# --- blending and truncation --------------------------------------------


async def test_blend_weights_both_signals(monkeypatch):
    docs = [chunk("a", _MAX_RRF_SCORE), chunk("b", _MAX_RRF_SCORE / 2)]
    monkeypatch.setattr(rerank_mod, "get_reranker", lambda: StubReranker({"a": 10.0, "b": 0.0}))

    result = await rerank_node(state(docs))

    top = result["retrieved_docs"][0]
    # a: rerank 1.0 (normalized top) * 0.5 + rrf 1.0 * 0.5
    assert top.id == "a"
    assert top.score == pytest.approx(RERANK_WEIGHT * 1.0 + (1 - RERANK_WEIGHT) * 1.0)


async def test_strong_rrf_match_survives_a_poor_reranker_score(monkeypatch):
    """The whole reason the blend exists: a chunk with an exact keyword match
    shouldn't be buried by cross-encoder miscalibration.

    Note the bound on what blending can do. Min-max puts the pool's weakest
    reranker score at exactly 0.0, so with RERANK_WEIGHT=0.5 even a perfect
    RRF (contributing 0.5) cannot outrank the reranker's own top pick. The
    blend lifts an under-scored keyword match above middling neighbours; it
    does not overrule the reranker outright.
    """
    docs = [
        chunk("keyword_hit", _MAX_RRF_SCORE),
        chunk("rerank_favoured", _MAX_RRF_SCORE * 0.02),
        chunk("weak", _MAX_RRF_SCORE * 0.01),
    ]
    scores = {"keyword_hit": 1.0, "rerank_favoured": 2.0, "weak": 0.0}
    monkeypatch.setattr(rerank_mod, "get_reranker", lambda: StubReranker(scores))

    result = await rerank_node(state(docs))

    # The cross-encoder rates rerank_favoured highest, but keyword_hit's
    # dominant RRF carries it to the top anyway.
    assert result["retrieved_docs"][0].id == "keyword_hit"


async def test_truncates_to_final_top_k(monkeypatch):
    docs = [chunk(f"c{i}", _MAX_RRF_SCORE * (1 - i / 20)) for i in range(15)]
    monkeypatch.setattr(rerank_mod, "get_reranker", lambda: StubReranker({f"c{i}": float(15 - i) for i in range(15)}))

    result = await rerank_node(state(docs))

    assert len(result["retrieved_docs"]) == FINAL_TOP_K


async def test_results_are_sorted_by_blended_score_descending(monkeypatch):
    docs = [chunk(f"c{i}", _MAX_RRF_SCORE * (i / 10)) for i in range(6)]
    monkeypatch.setattr(rerank_mod, "get_reranker", lambda: StubReranker({f"c{i}": float(i) for i in range(6)}))

    result = await rerank_node(state(docs))

    scores = [c.score for c in result["retrieved_docs"]]
    assert scores == sorted(scores, reverse=True)
