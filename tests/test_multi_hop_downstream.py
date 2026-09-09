import pytest
from app.graph.nodes.generator import _build_prompt
from app.providers.vectorstore.base import RetrievedChunk
from app.graph.nodes.rerank import rerank_node
from app.graph.nodes import rerank as rerank_mod

def test_generator_multi_line_prompt():
    state = {
        "query": "Original Q",
        "rewritten_query": "Sub Q1\nSub Q2",
        "history": [],
        "retrieved_docs": [RetrievedChunk(id="1", text="text", metadata={}, score=1.0)]
    }
    prompt, _ = _build_prompt(state)
    assert "Original question: Original Q" in prompt
    assert "This question has been decomposed into these sub-questions" in prompt
    assert "1. Sub Q1" in prompt
    assert "2. Sub Q2" in prompt

async def test_rerank_multi_line_query(monkeypatch):
    docs = [
        RetrievedChunk(id="a", text="a text", metadata={}, score=0.5),
        RetrievedChunk(id="b", text="b text", metadata={}, score=0.5)
    ]
    
    def fake_rerank(self, query, candidates):
        from dataclasses import replace
        if "Q1" in query:
            return [replace(c, score=1.0) if c.id == "a" else replace(c, score=0.0) for c in candidates]
        else:
            return [replace(c, score=1.0) if c.id == "b" else replace(c, score=0.0) for c in candidates]
            
    monkeypatch.setattr(rerank_mod, "get_reranker", lambda: type("Stub", (), {"rerank": fake_rerank})())
    
    state = {
        "query": "Q",
        "rewritten_query": "Sub Q1\nSub Q2",
        "retrieved_docs": docs
    }
    
    result = await rerank_node(state)
    scores = [c.score for c in result["retrieved_docs"]]
    assert len(scores) == 2
