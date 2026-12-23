"""What the rule builder may offer, read from the engine and never typed by hand.

Every list comes from the condition engine itself (the ``Literal`` types of the parts, the
indicator registry), so a part added to the engine shows up here with no second edit. This
reads no indicator Parquet: only the small benchmarks file, for the index names.
"""

from __future__ import annotations

from typing import Any, get_args

from pydantic import BaseModel

from config import settings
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


def _indicators(indexes: list[str]) -> list[dict[str, Any]]:
    """Indicator catalog with dynamic benchmark ``index`` choices from ``benchmarks.parquet``."""
    default_index = (
        settings.BENCHMARK_INDEX_CODE
        if settings.BENCHMARK_INDEX_CODE in indexes
        else (indexes[0] if indexes else settings.BENCHMARK_INDEX_CODE)
    )
    items = [item for item in describe_indicators() if item["name"] in INDICATOR_NAMES]
    for item in items:
        for param in item["parameters"]:
            if param["name"] == "index":
                param["choices"] = indexes
                param["default"] = default_index
    return items


def build_catalog() -> dict[str, Any]:
    """The whole catalog as plain data."""
    indexes = _indexes()
    return {
        "fields": _choices(FieldNode, "name"),
        "indexes": indexes,
        "index_fields": _choices(IndexNode, "name"),
        "indicators": _indicators(indexes),
        "window_stats": _choices(WindowNode, "stat"),
        "functions": _choices(FuncNode, "name"),
        "math_ops": _choices(MathNode, "op"),
        "compare_ops": _choices(CompareNode, "op"),
        "group_modes": _choices(GroupNode, "mode"),
    }
