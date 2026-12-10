"""Switched-off parts (``enabled`` is False) behave as if they were not in the tree.

``active_condition`` prunes a condition once, before it is evaluated, so every path that
evaluates (scans, "why it matched", strategy signals, backtests) skips the same parts.
"""

from __future__ import annotations

from src.conditions.nodes import ConditionError, GroupNode, Node


def is_on(node: Node) -> bool:
    """False only when the part is switched off (``enabled`` False); None or True is on."""
    return getattr(node, "enabled", None) is not False


def active_condition(node: Node) -> Node:
    """The condition without its switched-off children (and the groups they leave empty).

    A tree with nothing switched off comes back as the same object.
    """
    pruned = _prune(node)
    if pruned is None:
        raise ConditionError("Every rule is switched off")
    return pruned


def _prune(node: Node) -> Node | None:
    """``node`` without its switched-off parts, or None when nothing of it is left."""
    if not isinstance(node, GroupNode):
        return node
    kept = []
    changed = False
    for child in node.children:
        pruned = _prune(child) if is_on(child) else None
        changed = changed or pruned is not child
        if pruned is not None:
            kept.append(pruned)
    if not kept:
        return None
    if not changed:
        return node
    return GroupNode.model_validate(
        {
            "type": "group",
            "mode": node.mode,
            "children": kept,
            "label": node.label,
            "note": node.note,
        }
    )
