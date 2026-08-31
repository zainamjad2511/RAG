from app.config import get_llm_provider

SYSTEM_PROMPT = (
    "You write a short summary of what a document covers - its subject, "
    "purpose, and the kinds of topics/questions it could answer. This is "
    "shown to a routing model deciding whether a user's question needs this "
    "document, not to an end user - be concrete about topic coverage rather "
    "than generic ('an employee handbook covering PTO, benefits enrollment, "
    "and workplace conduct policies', not 'a helpful guide for employees'). "
    "2-3 sentences. Output only the summary, nothing else."
)

# A page or two of narrative text is enough to identify a document's topic -
# this keeps the ingestion-time LLM call cheap on a 40+ page handbook
# without needing the whole thing.
_MAX_INPUT_CHARS = 6000


async def generate_document_summary(text: str) -> str:
    llm = get_llm_provider()
    excerpt = text[:_MAX_INPUT_CHARS]
    summary = await llm.complete(excerpt, system=SYSTEM_PROMPT)
    return summary.strip()
