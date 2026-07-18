#!/usr/bin/env python3
"""Read the numeric subset of SDC used by this synthesis flow."""

from __future__ import annotations

import ast
import operator
import re
from dataclasses import dataclass
from pathlib import Path


VARIABLE = re.compile(r"\$(?:\{([A-Za-z_]\w*)\}|([A-Za-z_]\w*))")
NUMBER_TOKEN = r"(?:\$\{?[A-Za-z_]\w*\}?|[-+]?(?:\d+\.\d*|\.\d+|\d+))"


@dataclass(frozen=True)
class SdcConstraints:
    period_ns: float
    uncertainty_ns: float
    input_delay_max_ns: float
    output_delay_max_ns: float


def evaluate_expression(expression: str, variables: dict[str, float]) -> float:
    substituted = VARIABLE.sub(
        lambda match: str(variables[match.group(1) or match.group(2)]), expression
    )
    tree = ast.parse(substituted, mode="eval")
    binary = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
    }
    unary = {ast.UAdd: operator.pos, ast.USub: operator.neg}

    def visit(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in binary:
            return float(binary[type(node.op)](visit(node.left), visit(node.right)))
        if isinstance(node, ast.UnaryOp) and type(node.op) in unary:
            return float(unary[type(node.op)](visit(node.operand)))
        raise ValueError(f"Unsupported numeric SDC expression: {expression!r}")

    return visit(tree)


def parse_numeric_variables(text: str) -> dict[str, float]:
    variables: dict[str, float] = {}
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        match = re.fullmatch(r"set\s+([A-Za-z_]\w*)\s+(.+)", line)
        if not match:
            continue
        name, value = match.groups()
        expression_match = re.fullmatch(r"\[expr\s+\{(.+)\}\]", value.strip())
        try:
            if expression_match:
                variables[name] = evaluate_expression(expression_match.group(1), variables)
            elif re.fullmatch(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)", value.strip()):
                variables[name] = float(value)
            elif re.fullmatch(VARIABLE, value.strip()):
                variable_match = VARIABLE.fullmatch(value.strip())
                assert variable_match is not None
                variables[name] = variables[
                    variable_match.group(1) or variable_match.group(2)
                ]
        except KeyError as error:
            raise ValueError(f"SDC variable {name} uses undefined {error.args[0]}") from error
    return variables


def option_value(
    text: str, command: str, option: str, variables: dict[str, float]
) -> float:
    pattern = re.compile(
        rf"(?m)^\s*{re.escape(command)}\b[^\n]*?{re.escape(option)}\s+"
        rf"({NUMBER_TOKEN})"
    )
    match = pattern.search(text)
    if not match:
        raise ValueError(f"Could not find {command} {option} in SDC")
    token = match.group(1)
    if token.startswith("$"):
        variable_match = VARIABLE.fullmatch(token)
        assert variable_match is not None
        name = variable_match.group(1) or variable_match.group(2)
        if name not in variables:
            raise ValueError(f"Undefined SDC variable in {command}: {name}")
        return variables[name]
    return float(token)


def read_sdc_constraints(path: Path) -> SdcConstraints:
    text = path.read_text(encoding="utf-8")
    variables = parse_numeric_variables(text)
    constraints = SdcConstraints(
        period_ns=option_value(text, "create_clock", "-period", variables),
        uncertainty_ns=option_value(
            text, "set_clock_uncertainty", "-setup", variables
        ),
        input_delay_max_ns=option_value(
            text, "set_input_delay", "-max", variables
        ),
        output_delay_max_ns=option_value(
            text, "set_output_delay", "-max", variables
        ),
    )
    if constraints.period_ns <= 0:
        raise ValueError(f"Clock period must be positive in {path}")
    return constraints
