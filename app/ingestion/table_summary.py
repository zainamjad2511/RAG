from app.config import get_llm_provider

SYSTEM_PROMPT = (
    "You write a one-sentence summary of what a table contains - its topic, "
    "the categories/rows it covers, and the time period if shown. This "
    "summary is used for semantic search retrieval, not for stating exact "
    "figures - do not restate specific numbers from the table. Output only "
    "the summary sentence, nothing else."
)


async def generate_table_summary(markdown: str, context_text: str | None = None) -> str:
    llm = get_llm_provider()
    system = SYSTEM_PROMPT
    if context_text:
        system += f"\n\nHere is the surrounding narrative text from the document for context to help you understand the table's topic:\n\n{context_text}"
    summary = await llm.complete(markdown, system=system)
    return summary.strip()
