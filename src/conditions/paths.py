"""Where each true/false part sits in a condition tree.

A path is the part's place in the ORIGINAL tree (switched-off parts included): the root is
``""``, its children ``"0"``, ``"1"``, and their children ``"1.0"``, ``"1.1"`` (the same format
``active.py`` uses in its error messages). Counts and explanations are keyed by these paths.
"""

from __future__ import annotations

from src.conditions.active import active_condition
from src.conditions.nodes import ConditionError, GroupNode, Node


def true_false_paths(node: Node) -> list[tuple[str, Node]]:
    """The root and every group child at any depth, as ``(path, part)``, depth first.

    Switched-off parts are included (the caller decides what to do with them). Compares inside
    a window or an indicator source are not group children, so they are not listed.
    """
    found: list[tuple[str, Node]] = []
    _walk(node, "", found)
    return found


def active_parts(node: Node) -> list[tuple[str, Node, Node | None]]:
    """``true_false_paths`` plus each part's pruned form: ``(path, part, active)``.

    ``active`` is the part without its switched-off children, or None when it is "off": the
    part or one of its parents is switched off, or nothing is left of it after pruning. This
    is the one rule behind every line's ``on`` flag.
    """
    on_by_path: dict[str, bool] = {}
    found: list[tuple[str, Node, Node | None]] = []
    for path, part in true_false_paths(node):
        parent_on = on_by_path[path.rpartition(".")[0]] if path else True
        active = _active_or_none(part) if parent_on else None
        on_by_path[path] = active is not None
        found.append((path, part, active))
    return found


def _active_or_none(part: Node) -> Node | None:
    """The part without its switched-off children, or None when nothing is left of it."""
    try:
        return active_condition(part)
    except ConditionError:
        return None


def _walk(node: Node, path: str, found: list[tuple[str, Node]]) -> None:
    found.append((path, node))
    if not isinstance(node, GroupNode):
        return
    for index, child in enumerate(node.children):
        _walk(child, f"{path}.{index}" if path else str(index), found)
