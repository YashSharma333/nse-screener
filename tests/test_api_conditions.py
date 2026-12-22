"""GET /api/scans, GET /api/catalog and POST /api/conditions/check."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from config import settings
from src.computation import cache_reader


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def _compare(value: float, **extra: Any) -> dict[str, Any]:
    return {
        "type": "compare",
        "op": ">",
        "left": {"type": "field", "name": "close"},
        "right": {"type": "number", "value": value},
        **extra,
    }


def _group(*children: dict[str, Any], **extra: Any) -> dict[str, Any]:
    return {"type": "group", "mode": "all", "children": list(children), **extra}


def _check(client: TestClient, condition: Any) -> dict[str, Any]:
    response = client.post("/api/conditions/check", json={"condition": condition})
    assert response.status_code == 200
    return response.json()


def test_check_valid_tree_lines(client: TestClient) -> None:
    tree = _group(_compare(1), _group(_compare(2, enabled=False), _compare(3)))

    answer = _check(client, tree)

    assert answer["ok"] is True
    assert answer["errors"] == []
    assert [(line["path"], line["on"]) for line in answer["lines"]] == [
        ("", True),
        ("0", True),
        ("1", True),
        ("1.0", False),
        ("1.1", True),
    ]
    assert answer["lines"][3]["text"].endswith("(off)")


def test_check_a_part_below_an_off_group_is_off(client: TestClient) -> None:
    answer = _check(client, _group(_compare(1), _group(_compare(2), enabled=False)))

    assert {line["path"]: line["on"] for line in answer["lines"]} == {
        "": True,
        "0": True,
        "1": False,
        "1.0": False,
    }


def test_check_error_path_points_at_rule(client: TestClient) -> None:
    bad = _compare(1)
    bad["left"] = {"type": "indicator", "name": "rsi", "params": {"lenth": 14}}
    tree = _group(_compare(1), _group(bad, _compare(3)))

    answer = _check(client, tree)

    assert answer["ok"] is False
    assert answer["lines"] == []
    assert answer["errors"][0]["path"] == "1.0"
    assert answer["errors"][0]["message"]
    assert not answer["errors"][0]["message"].startswith("Value error")


def test_check_error_at_the_root_has_an_empty_path(client: TestClient) -> None:
    answer = _check(client, {"type": "nonsense"})

    assert answer["ok"] is False
    assert answer["errors"][0]["path"] == ""


@pytest.mark.parametrize("body", [[1, 2], "text", 5, None, {}])
def test_check_a_condition_that_is_not_an_object_with_a_type(client: TestClient, body: Any) -> None:
    answer = _check(client, body)

    assert answer == {
        "ok": False,
        "lines": [],
        "errors": [{"path": "", "message": "A condition is an object with a type"}],
    }


def test_check_all_rules_off_is_an_error_not_a_422(client: TestClient) -> None:
    answer = _check(client, _group(_compare(1, enabled=False)))

    assert answer["ok"] is False
    assert answer["lines"] == []
    assert answer["errors"] == [{"path": "", "message": "Every rule is switched off"}]


def test_check_a_group_broken_by_pruning_keeps_its_group_prefix(client: TestClient) -> None:
    tree = _group(
        _compare(1),
        {
            "type": "group",
            "mode": "any_2",
            "children": [_compare(2), _compare(3, enabled=False)],
        },
    )

    answer = _check(client, tree)

    assert answer["ok"] is False
    assert answer["errors"][0]["path"] == ""
    assert answer["errors"][0]["message"].startswith("Group 1:")


def test_check_lists_each_distinct_error_once_and_caps_them(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "API_CHECK_ERRORS_MAX", 3)
    broken = {"type": "compare", "op": "??", "left": 1, "right": 2}

    answer = _check(client, _group(*[broken] * 10))

    errors = answer["errors"]
    assert 1 <= len(errors) <= 3
    assert len({(item["path"], item["message"]) for item in errors}) == len(errors)


def test_check_reads_no_cache(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("the check must not read market data")

    monkeypatch.setattr(cache_reader, "iter_stock_batches", boom)

    assert _check(client, _group(_compare(1)))["ok"] is True


def _catalog(client: TestClient) -> dict[str, Any]:
    response = client.get("/api/catalog")
    assert response.status_code == 200
    return response.json()


def test_catalog_has_engine_indicators_only(client: TestClient) -> None:
    from src.conditions.nodes import INDICATOR_NAMES

    names = [item["name"] for item in _catalog(client)["indicators"]]

    assert names == list(INDICATOR_NAMES)
    assert "window" not in names
    assert "value" not in names


def test_catalog_index_fields_come_from_the_engine(client: TestClient) -> None:
    assert _catalog(client)["index_fields"] == ["open", "high", "low", "close"]


def test_catalog_indicator_shape(client: TestClient) -> None:
    macd = next(i for i in _catalog(client)["indicators"] if i["name"] == "macd")

    assert macd["summary"]
    assert macd["outputs"] == ["line", "signal", "histogram"]
    assert {"name": "fast", "type": "int", "default": 12} in macd["parameters"]


def test_catalog_indexes_are_empty_without_the_benchmarks_file(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    monkeypatch.setattr(settings, "BENCHMARKS_CACHE_PATH", tmp_path / "none.parquet")

    assert _catalog(client)["indexes"] == []


def test_catalog_indexes_come_from_the_benchmarks_file(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    import pandas as pd

    path = tmp_path / "benchmarks.parquet"
    pd.DataFrame(
        {
            "index_code": ["NIFTY 500", "NIFTY 50", "NIFTY 500"],
            "date": ["2026-12-01", "2026-12-01", "2026-12-02"],
            "close": [1.0, 2.0, 3.0],
        }
    ).to_parquet(path)
    monkeypatch.setattr(settings, "BENCHMARKS_CACHE_PATH", path)

    assert _catalog(client)["indexes"] == ["NIFTY 50", "NIFTY 500"]


def test_every_catalog_entry_is_valid(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    """A minimal valid compare for EACH entry: the guard against a hand-typed list drifting."""
    import pandas as pd

    from src.conditions import parse_condition

    path = tmp_path / "benchmarks.parquet"
    pd.DataFrame({"index_code": ["NIFTY 50"], "date": ["2026-12-01"], "close": [1.0]}).to_parquet(
        path
    )
    monkeypatch.setattr(settings, "BENCHMARKS_CACHE_PATH", path)
    catalog = _catalog(client)
    one = {"type": "number", "value": 1}
    close = {"type": "field", "name": "close"}

    def compare(left: dict[str, Any], op: str = ">", right: dict[str, Any] = one) -> None:
        parse_condition({"type": "compare", "op": op, "left": left, "right": right})

    assert catalog["fields"] and catalog["indexes"] and catalog["indicators"]
    for name in catalog["fields"]:
        compare({"type": "field", "name": name})
    assert catalog["index_fields"]
    for index in catalog["indexes"]:
        for field in catalog["index_fields"]:
            compare({"type": "index", "index": index, "name": field})
    for item in catalog["indicators"]:
        defaults = {
            p["name"]: p["default"]
            for p in item["parameters"]
            if "default" in p and p["name"] != "source"
        }
        compare({"type": "indicator", "name": item["name"], "params": defaults})
        for output in item["outputs"]:
            compare({"type": "indicator", "name": item["name"], "params": {"output": output}})
        for parameter in item["parameters"]:
            for choice in parameter.get("choices", []):
                params = {parameter["name"]: choice}
                compare({"type": "indicator", "name": item["name"], "params": params})
    for stat in catalog["window_stats"]:
        source = _compare(1) if stat == "count" else close
        compare({"type": "window", "stat": stat, "length": 5, "source": source})
    for function in catalog["functions"]:
        compare({"type": "func", "name": function, "arg": close})
    for op in catalog["math_ops"]:
        compare({"type": "math", "op": op, "left": close, "right": one})
    for op in catalog["compare_ops"]:
        compare(close, op)
    for mode in catalog["group_modes"]:
        children = [_compare(i) for i in range(1, 6)]
        parse_condition({"type": "group", "mode": mode, "children": children})


def _write_strategy(folder: Any, stem: str, name: str, description: str) -> None:
    from src.strategies.spec import StrategySpec

    template = next(settings.STRATEGY_LIBRARY_DIR.glob("*.json"))
    spec = StrategySpec.from_json(template).model_copy(
        update={"name": name, "description": description}
    )
    (folder / f"{stem}.json").write_text(spec.to_json())


def test_scans_lists_library_with_lines(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    from src.conditions import condition_to_dict
    from src.strategies.library import read_library

    _write_strategy(tmp_path, "b_second", "Second Scan", "Another idea")
    _write_strategy(tmp_path, "a_first", "First Scan", "An idea")
    (tmp_path / "broken.json").write_text("{not json")
    monkeypatch.setattr(settings, "STRATEGY_PUBLIC_DIR", tmp_path)

    response = client.get("/api/scans")

    assert response.status_code == 200
    scans = response.json()
    assert [(s["id"], s["name"], s["description"]) for s in scans] == [
        ("a_first", "First Scan", "An idea"),
        ("b_second", "Second Scan", "Another idea"),
    ]
    entry = dict(read_library(tmp_path))["a_first"].entry.condition
    assert scans[0]["condition"] == condition_to_dict(entry)
    assert scans[0]["lines"][0]["path"] == ""
    assert all({"path", "text", "on"} == set(line) for line in scans[0]["lines"])
    assert scans[0]["last_count"] is None


def test_scans_of_a_missing_library_is_empty(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    monkeypatch.setattr(settings, "STRATEGY_PUBLIC_DIR", tmp_path / "nope")

    assert client.get("/api/scans").json() == []


def test_scans_excludes_private_owner_library(client: TestClient) -> None:
    ids = {s["id"] for s in client.get("/api/scans").json()}
    assert ids == {"golden_cross", "near_52w_high", "rsi_oversold_bounce", "volume_surge"}
    assert ids.isdisjoint({"rsi_momentum_trail", "swing_momentum_2r", "swing_volume_atr_trail"})
