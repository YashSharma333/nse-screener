"""Tests for src/db/session.py."""

from __future__ import annotations

import os
import subprocess
import sys

from config.settings import PROJECT_ROOT
from src.db import session


def test_password_with_special_characters_survives_in_the_url(monkeypatch) -> None:
    """A password holding @ / : must not break the URL (an f-string would split it)."""
    monkeypatch.setenv("MYSQL_PASSWORD", "p@ss:w/rd")
    monkeypatch.setenv("MYSQL_HOST", "db.example.com")
    monkeypatch.setenv("MYSQL_PORT", "3307")

    url = session.build_database_url()

    assert url.password == "p@ss:w/rd"
    assert url.host == "db.example.com"
    assert url.port == 3307


def test_init_db_is_gone() -> None:
    """Schema changes go through Alembic only: no create_all helper may exist."""
    assert not hasattr(session, "init_db")


def test_importing_database_modules_sets_up_no_logging() -> None:
    """Importing src.db.session / data_service must not add log handlers (or create log files)."""
    code = (
        "import logging, src.db.session, src.db.data_service;"
        "print(len(logging.getLogger().handlers))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=True,
        env=os.environ,
    )
    assert proc.stdout.strip() == "0"
