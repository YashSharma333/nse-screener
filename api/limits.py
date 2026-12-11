"""Size cap on a posted condition, checked on the raw JSON before any validation.

Memory (1 GB server): a scan keeps one number column per part in memory, so one request with
thousands of parts could push the service past its memory limit. The raw body is counted first.
"""

from __future__ import annotations

from typing import Any

from config import settings

__all__ = ["condition_size_message", "count_parts"]


def count_parts(raw: Any, cap: int) -> int:
    """How many objects (dicts) the raw JSON holds; stops as soon as the count passes ``cap``.

    Iterative on purpose: a deeply nested body must not hit the recursion limit, and a huge
    body is not walked to the end once it is known to be too big.
    """
    count = 0
    pending = [raw]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            count += 1
            if count > cap:
                return count
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
    return count


def condition_size_message(raw: Any, cap: int | None = None) -> str | None:
    """A plain sentence when the condition has more than the allowed parts, else None."""
    cap = settings.API_CONDITION_NODES_MAX if cap is None else cap
    if count_parts(raw, cap) <= cap:
        return None
    return f"This condition has more than {cap} parts; the limit is {cap}."
