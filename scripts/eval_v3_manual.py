"""
Hand-labeled V3 verification set: 13 real Q/A pairs (ground truth pulled
directly from TableStore markdown across all 8 ingested filings) + 2 negative
controls (data genuinely not present, should be declined). Not a formal
eval harness (that's V5) - a manual spot-check across the full corpus before
calling V3 done.

Usage: python -m scripts.eval_v3_manual
"""

import asyncio

from app.graph.build_graph import get_compiled_graph

CASES = [
    ("JPM 10-K net income 2025/2024/2023?", "$57,048M / $58,471M / $49,552M"),
    ("JPM 10-K diluted EPS for 2025?", "$20.02"),
    ("JPM 10-Q net income for the three months ended June 30, 2026?", "$21,155M"),
    ("JPM 10-Q diluted EPS for the six months ended June 30, 2026?", "$13.63"),
    ("TSLA 10-K total revenues 2025/2024/2023?", "$94,827M / $97,690M / $96,773M"),
    ("TSLA 10-K automotive sales for 2025?", "$65,821M"),
    ("TSLA 10-Q total revenues for the three months ended June 30, 2026?", "$28,236M"),
    ("TSLA 10-Q energy generation and storage segment revenue, six months ended June 30, 2026?", "$5,547M"),
    ("JNJ 10-K sales to customers 2025/2024/2023?", "$94,193M / $88,821M / $85,159M"),
    ("JNJ 10-K net earnings for 2025?", "$26,804M"),
    ("JNJ 10-Q net earnings for the six months ended June 28, 2026?", "$10,769M"),
    ("AAPL 10-Q total net sales for the three months ended June 27, 2026?", "$109,417M"),
    ("AAPL 10-Q diluted EPS for the nine months ended June 27, 2026?", "$6.88"),
    ("What was JPMorgan's total headcount broken down by individual branch location?", "NOT IN FILING - should decline"),
    ("What was Tesla's marketing budget allocated specifically to social media advertising?", "NOT IN FILING - should decline"),
]


async def ask(graph, question: str) -> dict:
    state = {
        "session_id": "eval-v3-manual",
        "query": question,
        "rewritten_query": "",
        "history": [],
        "needs_rag": None,
        "retrieved_docs": [],
        "docs_sufficient": None,
        "retry_count": 0,
        "final_response": "",
    }
    return await graph.ainvoke(state)


async def main() -> None:
    graph = get_compiled_graph()
    for i, (question, expected) in enumerate(CASES, 1):
        result = await ask(graph, question)
        print(f"[{i}] Q: {question}")
        print(f"    EXPECTED: {expected}")
        print(f"    needs_rag={result.get('needs_rag')} sufficient={result.get('docs_sufficient')} retries={result.get('retry_count')}")
        print(f"    A: {result.get('final_response')}")
        print()


if __name__ == "__main__":
    asyncio.run(main())
