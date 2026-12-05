"""Exact rational arithmetic, with bounded AST size, magnitude and intermediate precision."""

import ast
import operator
import re
from collections.abc import Callable
from fractions import Fraction

OPS: dict[type[ast.operator], Callable[[Fraction, Fraction], Fraction]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
}
_LITERAL = re.compile(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")


def render(value: Fraction) -> str:
    """Emit a terminating decimal when short; otherwise return the exact reduced fraction."""
    if value.denominator == 1:
        return str(value.numerator)
    remainder = value.denominator
    powers = []
    for factor in (2, 5):
        power = 0
        while remainder % factor == 0:
            remainder //= factor
            power += 1
        powers.append(power)
    places = max(powers)
    if remainder != 1 or places > 32:
        return str(value)
    scaled = str(abs(value.numerator) * (10**places // value.denominator)).zfill(places + 1)
    return ("-" if value < 0 else "") + scaled[:-places] + "." + scaled[-places:]


def calculate(expression: str) -> str:
    if len(expression) > 256:
        raise ValueError("Expression too long")
    tree = ast.parse(expression, mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 80:
        raise ValueError("Expression too complex")

    def visit(node: ast.AST) -> Fraction:
        if isinstance(node, ast.Constant):
            # Parse the bounded source literal, not the AST float (which is rounded).
            literal = ast.get_source_segment(expression, node) or ""
            if not _LITERAL.fullmatch(literal):
                raise ValueError("Only decimal literals are supported")
            value = Fraction(literal)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            value = (-1 if isinstance(node.op, ast.USub) else 1) * visit(node.operand)
        elif isinstance(node, ast.BinOp) and type(node.op) in OPS:
            value = OPS[type(node.op)](visit(node.left), visit(node.right))
        else:
            raise ValueError("Unsupported arithmetic syntax")
        if (
            abs(value) > 10**15
            or value.numerator.bit_length() > 2048
            or value.denominator.bit_length() > 2048
        ):
            raise ValueError("Result outside safe range")
        return value

    return render(visit(tree.body))
