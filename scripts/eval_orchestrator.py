"""Measure the orchestrator's routing accuracy against labeled cases.

Why this exists as a script rather than a unit test: the decision is made by
an LLM, so it's a *statistical* property of a model + prompt pair, not a
deterministic one. Unit tests pin the code path (a malformed reply must
retrieve); only a repeated live run can tell you whether the prompt actually
works on the model you're deploying.

Routing errors are not symmetric, and the report separates them:
  - a false NO-RAG is severe: the question never reaches the documents, and
    the generator answers from pretrained knowledge with no citations
  - a false RAG is cheap: one discarded retrieval pass

Usage:  PYTHONPATH=. python scripts/eval_orchestrator.py [runs_per_case]
"""

import asyncio
import sys

from app.graph.corpus import corpus_summary
from app.graph.nodes.orchestrator import orchestrator_node

# (question, should_retrieve). The Valve entries are the measured regression:
# on the previous prompt, "the deal with the desks" skipped retrieval 4 runs
# out of 5 and produced invented detail about an ingested handbook.
CASES: list[tuple[str, bool]] = [
    ("At Valve, who decides what an employee should work on?", True),
    ("What is the deal with the desks at Valve?", True),
    ("Tell me about the company culture.", True),
    ("How does hiring work here?", True),
    ("How many PTO days do I get after 3 years of service?", True),
    ("What is the monthly premium for employee-only dental coverage?", True),
    ("What is the 401k contribution limit?", True),
    ("Can I sell unused PTO?", True),
    ("hi there", False),
    ("thanks, that was helpful!", False),
    ("What can you do?", False),
    ("Could you say that more briefly?", False),
]


async def main() -> None:
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 5

    print("Corpus context the orchestrator will see:")
    print("-" * 78)
    print(corpus_summary())
    print("-" * 78)
    print(f"\n{runs} runs per case\n")

    false_no_rag = false_rag = 0
    for question, want_rag in CASES:
        votes = []
        for _ in range(runs):
            result = await orchestrator_node({"query": question, "rewritten_query": None})
            votes.append(result["needs_rag"])

        got = sum(votes)
        wrong = sum(1 for v in votes if v != want_rag)
        if want_rag:
            false_no_rag += wrong
        else:
            false_rag += wrong

        label = "RAG" if want_rag else "no-RAG"
        mark = "  <-- SEVERE" if want_rag and wrong else ("  <-- wasteful" if wrong else "")
        print(f"  {got}/{runs} retrieved   want {label:6}  {question[:46]:48}{mark}")

    total = len(CASES) * runs
    print(f"\n  false NO-RAG (severe, ungrounded answers): {false_no_rag}/{total}")
    print(f"  false RAG    (cheap, wasted search)      : {false_rag}/{total}")


if __name__ == "__main__":
    asyncio.run(main())
