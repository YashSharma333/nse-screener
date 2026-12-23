"""
A condition part in plain words (for the scanner page and the CLI)
==================================================================
``describe(node)`` turns a part into short text such as ``EMA(close, 20) > SMA(close, 50)`` or
``volume > 1.5 × SMA(volume, 20) [1 day ago]``. It only reads the tree; nothing is computed.
"""

from __future__ import annotations

from collections.abc import Iterator

from src.computation.indicators.resolver import indicator_parameters
from src.conditions.active import is_on
from src.conditions.nodes import (
    CompareNode,
    FieldNode,
    FuncNode,
    GroupNode,
    IndexNode,
    IndicatorNode,
    MathNode,
    Node,
    NumberNode,
    WindowNode,
)

_MATH_SIGNS = {"+": "+", "-": "−", "*": "×", "/": "÷"}
_COMPARE_WORDS = {
    ">=": "≥",
    "<=": "≤",
    "!=": "≠",
    "crossed_above": "crosses above",
    "crossed_below": "crosses below",
}
_GROUP_WORDS = {
    "all": "all of",
    "any": "any 1 of",
    "any_1": "any 1 of",
    "any_2": "any 2 of",
    "any_3": "any 3 of",
    "any_4": "any 4 of",
    "any_5": "any 5 of",
}


def describe(node: Node) -> str:
    """Short, readable text for any part of a condition tree."""
    match node:
        case NumberNode():
            return f"{node.value:,.10g}"
        case FieldNode():
            return node.name + _ago(node.days_ago)
        case IndexNode():
            return f"{node.index} {node.name}" + _ago(node.days_ago)
        case IndicatorNode():
            return _indicator(node) + _ago(node.days_ago)
        case WindowNode():
            return f"{node.stat}({describe(node.source)}, {node.length})" + _ago(node.days_ago)
        case MathNode():
            return f"{_inner(node.left)} {_MATH_SIGNS[node.op]} {_inner(node.right)}"
        case FuncNode():
            return f"{node.name}({describe(node.arg)})"
        case CompareNode():
            op = _COMPARE_WORDS.get(node.op, node.op)
            return f"{describe(node.left)} {op} {describe(node.right)}"
        case GroupNode():
            prefix = "fails " if node.negate else ""
            words = f"{prefix}{_GROUP_WORDS[node.mode]} {len(node.children)} parts"
            return f"{node.label}: {words}" if node.label else words
    return str(node)


def describe_line(part: Node) -> str:
    """``describe(part)`` for a list of rules: a switched-off part gets `` (off)`` added."""
    return describe(part) if is_on(part) else f"{describe(part)} (off)"


def _indicator(node: IndicatorNode) -> str:
    """``SMA(close, 50)``: the source first (the default column when none is given)."""
    arguments = []
    if node.source is not None:
        arguments.append(describe(node.source))
    elif "source" in indicator_parameters(node.name):
        arguments.append("close")
    arguments += [_number_text(value) for value in node.params.values()]
    return f"{node.name.upper()}({', '.join(arguments)})"


def _number_text(value: object) -> str:
    return f"{value:,.10g}" if isinstance(value, int | float) else str(value)


def _inner(node: Node) -> str:
    """A nested math part gets brackets so the order of the sums stays clear."""
    text = describe(node)
    return f"({text})" if isinstance(node, MathNode) else text


def _ago(days: int) -> str:
    if days == 0:
        return ""
    return " [1 day ago]" if days == 1 else f" [{days} days ago]"


def top_level_parts(condition: Node) -> list[Node]:
    """The parts a user sees as a list: a group's children, or the condition itself."""
    return list(condition.children) if isinstance(condition, GroupNode) else [condition]


def iter_parts(node: Node) -> Iterator[Node]:
    """Every part of the tree, the node itself first."""
    yield node
    for child in _children(node):
        yield from iter_parts(child)


def _children(node: Node) -> list[Node]:
    match node:
        case IndicatorNode():
            return [node.source] if node.source is not None else []
        case WindowNode():
            return [node.source]
        case MathNode() | CompareNode():
            return [node.left, node.right]
        case FuncNode():
            return [node.arg]
        case GroupNode():
            return list(node.children)
    return []


def uses_rs_rating(node: Node) -> bool:
    """True when any part reads the RS Rating, so the scan must attach it to every batch."""
    return any(
        isinstance(part, FieldNode) and part.name == "rs_rating" for part in iter_parts(node)
    )


def uses_index(node: Node) -> bool:
    """True when any part reads an index price (or ``rs_line``), so benchmarks must be loaded."""
    return any(
        isinstance(part, IndexNode) or (isinstance(part, IndicatorNode) and part.name == "rs_line")
        for part in iter_parts(node)
    )
