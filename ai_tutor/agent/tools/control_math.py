from __future__ import annotations

import json
import math
import re
from typing import Any

import sympy as sp
from langchain_core.tools import tool
from sympy.parsing.sympy_parser import convert_xor, parse_expr, standard_transformations


MAX_COEFFICIENTS = 32
_TRANSFORMATIONS = standard_transformations + (convert_xor,)
_IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_SAFE_EXPRESSION = re.compile(r"^[0-9A-Za-z+\-*/^(),\s]*$")


class ControlMathInputError(ValueError):
    """Raised when a control-math request is outside the safe input contract."""


def _number(value: Any) -> sp.Expr:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ControlMathInputError("coefficients must be scalar numbers")
    if isinstance(value, float) and not math.isfinite(value):
        raise ControlMathInputError("coefficients must be finite")
    try:
        number = sp.Rational(str(value))
    except (TypeError, ValueError, sp.SympifyError) as exc:
        raise ControlMathInputError("invalid coefficient") from exc
    if abs(float(number)) > 1e12:
        raise ControlMathInputError("coefficient magnitude is too large")
    return number


def _coefficients(
    value: Any,
    *,
    name: str,
    allow_zero_polynomial: bool = False,
) -> list[sp.Expr]:
    if not isinstance(value, list) or not value or len(value) > MAX_COEFFICIENTS:
        raise ControlMathInputError(
            f"{name} must contain between 1 and {MAX_COEFFICIENTS} coefficients"
        )
    coefficients = [_number(item) for item in value]
    if not allow_zero_polynomial and all(item == 0 for item in coefficients):
        raise ControlMathInputError(f"{name} cannot be the zero polynomial")
    if coefficients[0] == 0:
        raise ControlMathInputError(f"{name} must not have a zero leading coefficient")
    return coefficients


def _poly(coefficients: list[sp.Expr], symbol: sp.Symbol) -> sp.Expr:
    degree = len(coefficients) - 1
    return sp.expand(
        sum(coefficient * symbol ** (degree - index) for index, coefficient in enumerate(coefficients))
    )


def _json_number(value: sp.Expr) -> int | float | str:
    value = sp.simplify(value)
    if value.is_Integer:
        return int(value)
    if value.is_Rational:
        return str(value)
    if value.is_Float:
        return float(value)
    return sp.sstr(value)


def _json_coefficients(polynomial: sp.Expr, symbol: sp.Symbol) -> list[int | float | str]:
    return [_json_number(value) for value in sp.Poly(polynomial, symbol).all_coeffs()]


def _sorted_expressions(values: list[sp.Expr]) -> list[sp.Expr]:
    def key(value: sp.Expr) -> tuple[float, float, str]:
        try:
            numeric = complex(sp.N(value))
            return (round(numeric.real, 12), round(numeric.imag, 12), sp.sstr(value))
        except (TypeError, ValueError):
            return (math.inf, math.inf, sp.sstr(value))

    return sorted(values, key=key)


def _roots(polynomial: sp.Expr, symbol: sp.Symbol) -> list[sp.Expr]:
    roots: list[sp.Expr] = []
    for root, multiplicity in sp.roots(polynomial, symbol).items():
        roots.extend([sp.simplify(root)] * int(multiplicity))
    return _sorted_expressions(roots)


def _parse_safe_expression(expression: Any, symbol_name: Any) -> tuple[sp.Expr, sp.Symbol]:
    if not isinstance(expression, str) or not expression.strip():
        raise ControlMathInputError("expression must be a non-empty string")
    if not isinstance(symbol_name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,15}", symbol_name):
        raise ControlMathInputError("symbol must be a simple identifier")
    if (
        "__" in expression
        or "." in expression
        or any(character in expression for character in "[]{}'\"\\:")
        or not _SAFE_EXPRESSION.fullmatch(expression)
    ):
        raise ControlMathInputError("expression contains unsafe syntax")

    symbol = sp.Symbol(symbol_name)
    approved_functions = {
        "sin": sp.sin,
        "cos": sp.cos,
        "exp": sp.exp,
        "sqrt": sp.sqrt,
        "Integer": sp.Integer,
        "Rational": sp.Rational,
    }
    allowed_names = set(approved_functions) | {symbol_name}
    identifiers = set(_IDENTIFIER.findall(expression))
    unknown = identifiers - allowed_names
    if unknown:
        raise ControlMathInputError(f"unknown identifier: {sorted(unknown)[0]}")

    try:
        parsed = parse_expr(
            expression,
            local_dict={symbol_name: symbol, **approved_functions},
            global_dict={},
            transformations=_TRANSFORMATIONS,
            evaluate=True,
        )
    except Exception as exc:
        raise ControlMathInputError("malformed expression") from exc
    if parsed.free_symbols - {symbol}:
        raise ControlMathInputError("expression contains undeclared symbols")
    return sp.simplify(parsed), symbol


def _base_payload(
    operation: str,
    normalized_input: dict[str, Any],
    *,
    steps: list[str],
    result: Any,
    latex: str,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "kind": "calculation",
        "operation": operation,
        "normalized_input": normalized_input,
        "steps": steps,
        "result": result,
        "latex": latex,
        "warnings": warnings or [],
    }


def _simplify_transfer(arguments: dict[str, Any]) -> dict[str, Any]:
    numerator = _coefficients(arguments.get("numerator"), name="numerator", allow_zero_polynomial=True)
    denominator = _coefficients(arguments.get("denominator"), name="denominator")
    symbol = sp.Symbol("s")
    numerator_expr = _poly(numerator, symbol)
    denominator_expr = _poly(denominator, symbol)
    cancelled = sp.cancel(numerator_expr / denominator_expr)
    simplified_numerator, simplified_denominator = sp.fraction(cancelled)
    numerator_values = _json_coefficients(simplified_numerator, symbol)
    denominator_values = _json_coefficients(simplified_denominator, symbol)
    payload = _base_payload(
        "simplify_transfer",
        {"numerator": [_json_number(v) for v in numerator], "denominator": [_json_number(v) for v in denominator]},
        steps=["Construct numerator and denominator polynomials.", "Cancel common polynomial factors."],
        result=sp.sstr(cancelled),
        latex=sp.latex(cancelled),
    )
    payload.update({"numerator": numerator_values, "denominator": denominator_values})
    return payload


def _poles_zeros(arguments: dict[str, Any]) -> dict[str, Any]:
    numerator = _coefficients(arguments.get("numerator"), name="numerator", allow_zero_polynomial=True)
    denominator = _coefficients(arguments.get("denominator"), name="denominator")
    symbol = sp.Symbol("s")
    numerator_expr = _poly(numerator, symbol)
    denominator_expr = _poly(denominator, symbol)
    poles = _roots(denominator_expr, symbol)
    zeros = [] if numerator_expr == 0 else _roots(numerator_expr, symbol)
    pole_strings = [sp.sstr(value) for value in poles]
    zero_strings = [sp.sstr(value) for value in zeros]
    stable = bool(poles) and all(float(sp.re(sp.N(value))) < 0 for value in poles)
    payload = _base_payload(
        "poles_zeros",
        {"numerator": [_json_number(v) for v in numerator], "denominator": [_json_number(v) for v in denominator]},
        steps=["Build the transfer-function polynomials.", "Solve numerator and denominator roots."],
        result={"poles": pole_strings, "zeros": zero_strings, "stable": stable},
        latex=sp.latex(numerator_expr / denominator_expr),
    )
    payload.update({"poles": pole_strings, "zeros": zero_strings, "stable": stable})
    return payload


def _routh(arguments: dict[str, Any]) -> dict[str, Any]:
    coefficients = _coefficients(arguments.get("coefficients"), name="coefficients")
    row_count = len(coefficients)
    column_count = (row_count + 1) // 2
    epsilon = sp.Symbol("epsilon", positive=True)
    table = [[sp.S.Zero for _ in range(column_count)] for _ in range(row_count)]
    table[0][: len(coefficients[0::2])] = coefficients[0::2]
    if row_count > 1:
        table[1][: len(coefficients[1::2])] = coefficients[1::2]
    warnings: list[str] = []

    for row in range(2, row_count):
        previous = table[row - 1]
        if all(value == 0 for value in previous):
            order = row_count - (row - 2) - 1
            previous[:] = [
                sp.simplify(table[row - 2][column] * (order - 2 * column))
                for column in range(column_count)
            ]
            warnings.append("Applied the auxiliary-polynomial rule to an all-zero row.")
        if previous[0] == 0:
            previous[0] = epsilon
            warnings.append("Replaced a zero leading element with positive epsilon.")
        for column in range(column_count - 1):
            table[row][column] = sp.simplify(
                (
                    previous[0] * table[row - 2][column + 1]
                    - table[row - 2][0] * previous[column + 1]
                )
                / previous[0]
            )

    first_column = [sp.simplify(row[0]) for row in table]
    signs: list[int] = []
    for value in first_column:
        numeric = float(sp.N(value.subs(epsilon, sp.Rational(1, 10**9))))
        if numeric > 0:
            signs.append(1)
        elif numeric < 0:
            signs.append(-1)
    sign_changes = sum(left != right for left, right in zip(signs, signs[1:]))
    serialized_table = [[sp.sstr(value) for value in row] for row in table]
    serialized_first = [sp.sstr(value) for value in first_column]
    payload = _base_payload(
        "routh",
        {"coefficients": [_json_number(value) for value in coefficients]},
        steps=["Arrange alternating coefficients in the first two rows.", "Compute each remaining row using the Routh recurrence."],
        result={"table": serialized_table, "first_column": serialized_first, "sign_changes": sign_changes},
        latex=sp.latex(sp.Matrix(table)),
        warnings=warnings,
    )
    payload.update({"table": serialized_table, "first_column": serialized_first, "sign_changes": sign_changes})
    return payload


def _solve(arguments: dict[str, Any]) -> dict[str, Any]:
    expression, symbol = _parse_safe_expression(arguments.get("expression"), arguments.get("symbol"))
    solutions = _sorted_expressions([sp.simplify(value) for value in sp.solve(expression, symbol)])
    serialized = [sp.sstr(value) for value in solutions]
    payload = _base_payload(
        "solve",
        {"expression": sp.sstr(expression), "symbol": str(symbol)},
        steps=["Parse the expression with the declared symbol only.", "Solve the equation expression = 0."],
        result=serialized,
        latex=sp.latex(sp.Eq(expression, 0)),
    )
    payload["solutions"] = serialized
    return payload


def _steady_state_error(arguments: dict[str, Any]) -> dict[str, Any]:
    numerator = _coefficients(arguments.get("numerator"), name="numerator", allow_zero_polynomial=True)
    denominator = _coefficients(arguments.get("denominator"), name="denominator")
    input_type = arguments.get("input", "step")
    input_orders = {"step": 1, "ramp": 2, "parabolic": 3}
    if input_type not in input_orders:
        raise ControlMathInputError("input must be step, ramp, or parabolic")
    symbol = sp.Symbol("s", positive=True)
    loop_transfer = _poly(numerator, symbol) / _poly(denominator, symbol)
    reference = 1 / symbol ** input_orders[input_type]
    error_transform = sp.simplify(reference / (1 + loop_transfer))
    error = sp.simplify(sp.limit(symbol * error_transform, symbol, 0, dir="+"))
    serialized = sp.sstr(error)
    payload = _base_payload(
        "steady_state_error",
        {
            "numerator": [_json_number(value) for value in numerator],
            "denominator": [_json_number(value) for value in denominator],
            "input": input_type,
        },
        steps=["Form the unity-feedback error transfer function.", "Apply the final value theorem as s approaches zero."],
        result=serialized,
        latex=sp.latex(error),
    )
    payload["steady_state_error"] = serialized
    return payload


_OPERATIONS = {
    "simplify_transfer": _simplify_transfer,
    "poles_zeros": _poles_zeros,
    "routh": _routh,
    "solve": _solve,
    "steady_state_error": _steady_state_error,
}


def run_control_math(operation: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if operation not in _OPERATIONS:
        raise ControlMathInputError(f"unsupported operation: {operation}")
    if not isinstance(arguments, dict):
        raise ControlMathInputError("arguments must be an object")
    return _OPERATIONS[operation](arguments)


@tool("control_math")
def control_math(operation: str, arguments: dict[str, Any]) -> str:
    """Run a whitelisted symbolic or control-theory calculation with verifiable steps."""
    return json.dumps(run_control_math(operation, arguments), ensure_ascii=False)
