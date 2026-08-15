from app.config import get_llm_provider

SYSTEM_PROMPT = (
    "You write a one-sentence summary of what a table contains - its topic, "
    "the categories/rows it covers, and the time period if shown. This "
    "summary is used for semantic search retrieval, not for stating exact "
    "figures - do not restate specific numbers from the table. Output only "
    "the summary sentence, nothing else."
)


async def generate_table_summary(markdown: str) -> str:
    llm = get_llm_provider()
    summary = await llm.complete(markdown, system=SYSTEM_PROMPT)
    return summary.strip()
