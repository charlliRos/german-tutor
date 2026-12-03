"""Safe arithmetic for OSN calculation templates (see CONTENT_FORMAT.md, "OSN classes", calc items).

Expressions are parsed with `ast` and walked against an allow-list, never run as code. Anything not on
the list, and any result that isn't a finite real number, is a ValueError, so a bad template can't hang
or crash the app.
"""
from __future__ import annotations

import ast
import math
import random

CONSTANTS = {"pi": math.pi, "e": math.e, "R": 8.314, "F": 96485.0, "NA": 6.022e23, "Kw": 1e-14}
MAX_EXPONENT = 1000  # |exponent| above this is refused: no template needs it and it could hang the app
MAX_LENGTH = 2000


def _round(x: float, ndigits: float | None = None) -> float:
    if ndigits is None:
        return float(round(x))
    if ndigits != int(ndigits):
        raise ValueError("round() digits must be a whole number")
    return float(round(x, int(ndigits)))


FUNCTIONS = {
    "log": (math.log10, 1, 1),
    "ln": (math.log, 1, 1),
    "exp": (math.exp, 1, 1),
    "sqrt": (math.sqrt, 1, 1),
    "abs": (abs, 1, 1),
    "round": (_round, 1, 2),
}

_BINARY = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
}


def _number(value) -> float:
    if isinstance(value, complex) or not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError("not a real number")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("result is not finite")
    return value


def _eval(node: ast.AST, env: dict) -> float:
    if isinstance(node, ast.Expression):
        return _eval(node.body, env)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError(f"{node.value!r} is not a number")
        return _number(node.value)
    if isinstance(node, ast.Name):
        if node.id in env:
            return _number(env[node.id])
        if node.id in CONSTANTS:
            return CONSTANTS[node.id]
        raise ValueError(f"unknown name {node.id}")
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _eval(node.operand, env)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        left, right = _eval(node.left, env), _eval(node.right, env)
        if isinstance(node.op, ast.Pow):
            if abs(right) > MAX_EXPONENT:
                raise ValueError("exponent too large")
            return _number(left ** right)
        op = _BINARY.get(type(node.op))
        if op is None:
            raise ValueError(f"operator {type(node.op).__name__} not allowed")
        return _number(op(left, right))
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
            raise ValueError("only log, ln, exp, sqrt, abs and round can be called")
        func, least, most = FUNCTIONS[node.func.id]
        if node.keywords or not least <= len(node.args) <= most:
            raise ValueError(f"wrong arguments for {node.func.id}")
        if any(isinstance(a, ast.Starred) for a in node.args):
            raise ValueError("starred arguments not allowed")
        return _number(func(*(_eval(a, env) for a in node.args)))
    raise ValueError(f"{type(node).__name__} not allowed")


def evaluate(expr: str, env: dict[str, float]) -> float:
    """The value of `expr` with `env` (and CONSTANTS) for names. ValueError for anything not allowed."""
    if not isinstance(expr, str):
        raise ValueError("expression must be text")
    if len(expr) > MAX_LENGTH:
        raise ValueError("expression too long")
    try:
        tree = ast.parse(expr.strip(), mode="eval")
        return _eval(tree, env)
    except ValueError:
        raise
    except (SyntaxError, ZeroDivisionError, OverflowError, RecursionError, MemoryError, TypeError) as exc:
        raise ValueError(f"can't evaluate {expr!r}: {exc}") from None


def _draw(name: str, spec, rng: random.Random) -> float:
    if (not isinstance(spec, list) or len(spec) != 3
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in spec)):
        raise ValueError(f"var {name} needs [lo, hi, decimals]")
    lo, hi, decimals = spec
    if lo > hi or decimals != int(decimals) or decimals < 0:
        raise ValueError(f"var {name}: needs lo <= hi and whole decimals >= 0")
    decimals = int(decimals)
    scale = 10 ** decimals
    # the lowest and highest values with that many decimals inside [lo, hi] (round(.., 9) absorbs float noise)
    first = math.ceil(round(lo * scale, 9)) / scale
    last = math.floor(round(hi * scale, 9)) / scale
    if first > last:
        raise ValueError(f"var {name}: no value with {decimals} decimals between {lo} and {hi}")
    value = min(max(round(rng.uniform(lo, hi), decimals), first), last)  # rounding never leaves the range
    return int(round(value)) if decimals == 0 else round(value, decimals)


def instantiate(template: dict, rng: random.Random) -> dict:
    """Draw the template's variables and work out its answer and step values.

    Returns {"values", "answer", "steps": [{"text", "value"}], "unit", "tolerance"}. Step texts are
    returned as written ("{m}" placeholders are filled in by whoever shows them). ValueError when the
    template is malformed or an expression can't be evaluated with the drawn values.
    """
    if not isinstance(template, dict) or not isinstance(template.get("vars"), dict):
        raise ValueError("template needs vars")
    if not isinstance(template.get("answer"), str):
        raise ValueError("template needs an answer expression")
    values = {name: _draw(name, spec, rng) for name, spec in template["vars"].items()}
    steps = []
    raw_steps = template.get("steps", [])
    if not isinstance(raw_steps, list):
        raise ValueError("steps must be a list")
    for step in raw_steps:
        if not isinstance(step, dict) or not isinstance(step.get("text"), str):
            raise ValueError("each step needs text and expr")
        steps.append({"text": step["text"], "value": evaluate(step.get("expr"), values)})
    tolerance = template.get("tolerance", 0.01)
    if (isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)) or not math.isfinite(tolerance)
            or tolerance < 0):
        raise ValueError("tolerance must be a finite number >= 0")
    unit = template.get("unit", "")
    return {"values": values, "answer": evaluate(template["answer"], values), "steps": steps,
            "unit": unit if isinstance(unit, str) else "", "tolerance": float(tolerance)}
