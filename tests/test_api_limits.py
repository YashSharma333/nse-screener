"""The size cap on posted conditions: counted on the raw body, before any validation."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.limits import condition_size_message, count_parts
from api.main import create_app
from config import settings

CLOSE = {"type": "field", "name": "close"}
ONE = {"type": "number", "value": 1}
RULE = {"type": "compare", "op": ">", "left": CLOSE, "right": ONE}  # 3 parts


def _tree(parts: int) -> dict[str, Any]:
    """A valid group with exactly ``parts`` dicts (1 group + whole rules + padding fields)."""
    rules = (parts - 1) // 3
    tree: dict[str, Any] = {"type": "group", "mode": "all", "children": [RULE] * rules}
    for pad in range((parts - 1) % 3):  # one extra dict each, in a note-free spare slot
        tree["children"].append({"type": "number", "value": pad})
    return tree


def test_count_parts_counts_every_object() -> None:
    assert count_parts(RULE, cap=100) == 3
    assert count_parts({"type": "group", "children": [RULE, RULE]}, cap=100) == 7
    assert count_parts("text", cap=100) == 0


def test_count_parts_stops_just_past_the_cap() -> None:
    assert count_parts(_tree(1000), cap=10) == 11


def test_count_parts_handles_deep_nesting_without_recursion() -> None:
    node: dict[str, Any] = {"type": "group", "children": []}
    for _ in range(5000):
        node = {"type": "group", "children": [node]}
    assert count_parts(node, cap=10_000) == 5001


def test_message_names_the_limit() -> None:
    assert condition_size_message(_tree(5), cap=10) is None
    message = condition_size_message(_tree(50), cap=10)
    assert message == "This condition has more than 10 parts; the limit is 10."


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def test_cap_is_exactly_the_limit_on_every_route(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "API_CONDITION_NODES_MAX", 10)
    at_limit, over = _tree(10), _tree(11)
    assert count_parts(at_limit, cap=99) == 10 and count_parts(over, cap=99) == 11

    # At the limit the size check passes (a 503 / 200 comes from later steps, never the cap).
    assert client.post("/api/scan", json={"condition": at_limit}).status_code == 503
    explain = {"symbol": "AAA", "condition": at_limit}
    assert client.post("/api/explain", json=explain).status_code == 503
    assert client.post("/api/conditions/check", json={"condition": at_limit}).json()["ok"] is True

    expected = "This condition has more than 10 parts; the limit is 10."
    scan = client.post("/api/scan", json={"condition": over})
    assert (scan.status_code, scan.json()) == (422, {"detail": expected})
    explained = client.post("/api/explain", json={"symbol": "AAA", "condition": over})
    assert (explained.status_code, explained.json()) == (422, {"detail": expected})
    check = client.post("/api/conditions/check", json={"condition": over})
    assert check.status_code == 200
    assert check.json() == {
        "ok": False,
        "lines": [],
        "errors": [{"path": "", "message": expected}],
    }
