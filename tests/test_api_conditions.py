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
