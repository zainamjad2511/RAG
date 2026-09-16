import ast
import json
import logging
import operator
from typing import Any

from app.config import get_llm_provider
from app.graph.context import build_context
from app.graph.state import GraphState

logger = logging.getLogger("agentic_rag.reasoning")

SYSTEM_PROMPT = """You are a data analyst. The user has asked a question that requires extracting numbers from the provided tables and performing math.
Here are the relevant document excerpts (including tables as markdown):

{context}

Original question: {query}

If the question requires calculating or matching values across these tables, extract the exact numbers from the text/tables and output a JSON object with two fields:
1. "variables": A dictionary mapping variable names to the extracted numeric values.
2. "expression": A mathematical expression string using those variables (supported operators: +, -, *, /, **).

Output ONLY the JSON object. No explanation, no markdown formatting.
Example:
{{"variables": {{"pto_limit": 120, "accrued": 45}}, "expression": "pto_limit - accrued"}}

If no math is needed to answer the question, output EXACTLY the word: NONE"""

def _safe_eval(expr: str, variables: dict[str, float]) -> float:
    allowed_operators = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.Pow: operator.pow,
        ast.USub: operator.neg,
        ast.UAdd: operator.pos,
    }

    def _eval(node):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)):
                return node.value
            raise ValueError(f"Disallowed constant type: {type(node.value)}")
        elif isinstance(node, ast.Num):  # Python < 3.8 compat
            return node.n
        elif isinstance(node, ast.BinOp):
            return allowed_operators[type(node.op)](_eval(node.left), _eval(node.right))
        elif isinstance(node, ast.UnaryOp):
            return allowed_operators[type(node.op)](_eval(node.operand))
        elif isinstance(node, ast.Name):
            if node.id in variables:
                return float(variables[node.id])
            raise ValueError(f"Undefined variable: {node.id}")
        else:
            raise ValueError(f"Unsupported syntax: {type(node)}")

    return _eval(ast.parse(expr, mode='eval').body)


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
    
    # We use temperature=0 for structural output
    response = await llm.complete(prompt, system="", temperature=0)
    response = response.strip()
    
    if response == "NONE" or not response:
        return {"reasoning_output": None}

    try:
        if response.startswith("```json"):
            response = response[7:-3].strip()
        
        parsed = json.loads(response)
        if "expression" not in parsed or "variables" not in parsed:
            raise ValueError("Missing required fields in JSON")
            
        result = _safe_eval(parsed["expression"], parsed["variables"])
        output = f"Calculation result: {result} (Expression: {parsed['expression']})"
    except Exception as e:
        logger.warning("Reasoning execution failed: %r", e)
        output = f"Error executing calculation: {e}"

    return {"reasoning_output": output}
