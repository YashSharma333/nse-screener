"""What the rule builder may offer, read from the engine and never typed by hand.

Every list comes from the condition engine itself (the ``Literal`` types of the parts, the
indicator registry), so a part added to the engine shows up here with no second edit. This
reads no indicator Parquet: only the small benchmarks file, for the index names.
"""

from __future__ import annotations

from typing import Any, get_args

from pydantic import BaseModel

from src.computation import cache_reader
from src.computation.indicators.resolver import describe_indicators
from src.conditions.nodes import (
    INDICATOR_NAMES,
    CompareNode,
    FieldNode,
    FuncNode,
    GroupNode,
    IndexNode,
    MathNode,
    WindowNode,
)


def _choices(model: type[BaseModel], field: str) -> list[str]:
    """The allowed values of a ``Literal`` field of a part."""
    annotation: Any = model.model_fields[field].annotation
    values = get_args(annotation)
    if not values:
        raise TypeError(f"{model.__name__}.{field} is not a Literal")
    return [str(value) for value in values]


def _indexes() -> list[str]:
    """The stored index names; empty when the benchmarks file is missing."""
    benchmarks = cache_reader.read_benchmarks()
    return sorted(str(code) for code in benchmarks["index_code"].unique())


def build_catalog() -> dict[str, Any]:
    """The whole catalog as plain data."""
    return {
        # rs_rating is a valid field for the API, but the web app's own list of field names does not
        # have it yet, so the rule builder must not offer it (add it there first, then drop this).
        "fields": [name for name in _choices(FieldNode, "name") if name != "rs_rating"],
        "indexes": _indexes(),
        "index_fields": _choices(IndexNode, "name"),
        "indicators": [item for item in describe_indicators() if item["name"] in INDICATOR_NAMES],
        "window_stats": _choices(WindowNode, "stat"),
        "functions": _choices(FuncNode, "name"),
        "math_ops": _choices(MathNode, "op"),
        "compare_ops": _choices(CompareNode, "op"),
        "group_modes": _choices(GroupNode, "mode"),
    }
