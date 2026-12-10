"""Where each true/false part sits in a condition tree.

A path is the part's place in the ORIGINAL tree (switched-off parts included): the root is
``""``, its children ``"0"``, ``"1"``, and their children ``"1.0"``, ``"1.1"`` (the same format
``active.py`` uses in its error messages). Counts and explanations are keyed by these paths.
"""

from __future__ import annotations

from src.conditions.nodes import GroupNode, Node


def true_false_paths(node: Node) -> list[tuple[str, Node]]:
    """The root and every group child at any depth, as ``(path, part)``, depth first.

    Switched-off parts are included (the caller decides what to do with them). Compares inside
    a window or an indicator source are not group children, so they are not listed.
    """
    found: list[tuple[str, Node]] = []
    _walk(node, "", found)
    return found


def _walk(node: Node, path: str, found: list[tuple[str, Node]]) -> None:
    found.append((path, node))
    if not isinstance(node, GroupNode):
        return
    for index, child in enumerate(node.children):
        _walk(child, f"{path}.{index}" if path else str(index), found)
