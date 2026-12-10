"""Switched-off parts (``enabled`` is False) behave as if they were not in the tree.

``active_condition`` prunes a condition once, before it is evaluated, so every path that
evaluates (scans, "why it matched", strategy signals, backtests) skips the same parts.
"""

from __future__ import annotations

from pydantic import ValidationError

from src.conditions.nodes import ConditionError, GroupNode, Node


def is_on(node: Node) -> bool:
    """False only when the part is switched off (``enabled`` False); None or True is on."""
    return getattr(node, "enabled", None) is not False


def active_condition(node: Node) -> Node:
    """The condition without its switched-off children (and the groups they leave empty).

    A tree with nothing switched off comes back as the same object. Raises ``ConditionError``
    when nothing is left, or when pruning leaves a group breaking its own rule (for example
    ``any_2`` with one child); that message starts with the group's place in the original tree.
    """
    pruned = _prune(node, "root") if is_on(node) else None
    if pruned is None:
        raise ConditionError("Every rule is switched off")
    return pruned


def _prune(node: Node, path: str) -> Node | None:
    """``node`` without its switched-off parts, or None when nothing of it is left.

    ``path`` is where ``node`` sits in the ORIGINAL tree ("root", "1", "1.0"), for errors.
    """
    if not isinstance(node, GroupNode):
        return node
    kept = []
    changed = False
    for index, child in enumerate(node.children):
        child_path = str(index) if path == "root" else f"{path}.{index}"
        pruned = _prune(child, child_path) if is_on(child) else None
        changed = changed or pruned is not child
        if pruned is not None:
            kept.append(pruned)
    if not kept:
        return None
    if not changed:
        return node
    return _rebuild(node, kept, path)


def _rebuild(group: GroupNode, children: list[Node], path: str) -> GroupNode:
    """The same group with fewer children, checked by the group's own rules."""
    try:
        return GroupNode.model_validate(
            {
                "type": "group",
                "mode": group.mode,
                "children": children,
                "label": group.label,
                "note": group.note,
            }
        )
    except ValidationError as error:
        message = error.errors()[0]["msg"].removeprefix("Value error, ")
        raise ConditionError(f"Group {path}: {message}") from error
