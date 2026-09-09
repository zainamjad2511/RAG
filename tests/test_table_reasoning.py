import pytest
from app.graph.nodes.table_reasoning import _safe_eval

def test_safe_eval_basic_math():
    variables = {"a": 10, "b": 5}
    assert _safe_eval("a + b", variables) == 15
    assert _safe_eval("a - b", variables) == 5
    assert _safe_eval("a * b", variables) == 50
    assert _safe_eval("a / b", variables) == 2
    assert _safe_eval("a ** 2", variables) == 100
    assert _safe_eval("-a", variables) == -10
    assert _safe_eval("+b", variables) == 5
    assert _safe_eval("(a + b) * 2", variables) == 30

def test_safe_eval_security_isolation():
    variables = {"a": 10}
    
    # import os is a statement, not an eval expression
    with pytest.raises(SyntaxError):
        _safe_eval("import os", variables)
        
    # Calling a function (Call node) is not supported
    with pytest.raises(ValueError, match="Unsupported syntax"):
        _safe_eval("__import__('os')", variables)
        
    # Attribute access (Attribute node) is not supported
    with pytest.raises(ValueError, match="Unsupported syntax"):
        _safe_eval("a.__class__", variables)

    # Undefined variable
    with pytest.raises(ValueError, match="Undefined variable: c"):
        _safe_eval("a + c", variables)
