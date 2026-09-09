import io
import re
import sys
import logging

from app.config import get_llm_provider
from app.graph.context import build_context
from app.graph.state import GraphState

logger = logging.getLogger("agentic_rag.reasoning")

SYSTEM_PROMPT = """You are a Python data analyst. The user has asked a question that may require math, logic, or joining values across the provided tables/documents.
Here are the relevant document excerpts (including tables as markdown):

{context}

Original question: {query}

If the question requires calculating or matching values across these tables, write a Python script to compute the answer and print it to stdout. 
Do not explain your code. Do not output anything other than a valid Python code block starting with ```python and ending with ```.
Assume standard libraries and pandas are available.
If no math or data analysis is needed to answer the question, output EXACTLY the word: NONE"""

def _run_sandbox(code: str) -> str:
    captured_output = io.StringIO()
    original_stdout = sys.stdout
    sys.stdout = captured_output
    try:
        # Import common things the LLM might need
        local_env = {}
        exec("import pandas as pd\nimport io\nimport json", {}, local_env)
        exec(code, {}, local_env)
        return captured_output.getvalue().strip()
    except Exception as e:
        logger.warning("Sandbox execution failed: %r", e)
        return f"Error executing calculation: {e}"
    finally:
        sys.stdout = original_stdout


async def table_reasoning_node(state: GraphState) -> dict:
    if not state.get("retrieved_docs"):
        return {"reasoning_output": None}

    # Only run if a table is actually in the context
    has_table = any(c.metadata.get("table_id") or "TABLE:" in c.text for c in state["retrieved_docs"])
    if not has_table:
        return {"reasoning_output": None}

    llm = get_llm_provider()
    context, _ = build_context(state["retrieved_docs"])
    prompt = SYSTEM_PROMPT.format(context=context, query=state["query"])
    
    # We use temperature=0 for coding
    response = await llm.complete(prompt, system="", temperature=0)
    response = response.strip()
    
    if response == "NONE" or not response:
        return {"reasoning_output": None}

    # Extract python code if it used markdown blocks
    match = re.search(r"```python\s*(.*?)\s*```", response, re.DOTALL)
    if match:
        code = match.group(1)
    else:
        # Fallback if it just output raw code without markdown blocks
        code = response.replace("```", "").strip()
        
    output = _run_sandbox(code)
    return {"reasoning_output": output}
