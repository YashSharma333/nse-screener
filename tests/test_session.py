"""Tests for src/db/session.py."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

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


def _sqlite_sessions(monkeypatch) -> Engine:
    """Point get_db at an in-memory SQLite database; return the engine."""
    engine = create_engine("sqlite://")
    monkeypatch.setattr(session, "SessionLocal", sessionmaker(bind=engine))
    return engine


def test_get_db_commits_on_a_clean_exit(monkeypatch) -> None:
    engine = _sqlite_sessions(monkeypatch)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE t (x INTEGER)"))

    with session.get_db() as db:
        db.execute(text("INSERT INTO t VALUES (1)"))

    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM t")).scalar() == 1


def test_get_db_rolls_back_and_re_raises_on_an_error(monkeypatch) -> None:
    """A failing block must leave nothing half-written and must not hide the error."""
    engine = _sqlite_sessions(monkeypatch)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE t (x INTEGER)"))

    def insert_then_fail() -> None:
        with session.get_db() as db:
            db.execute(text("INSERT INTO t VALUES (1)"))
            raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        insert_then_fail()

    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM t")).scalar() == 0


def test_check_connection_is_true_for_a_working_database(monkeypatch) -> None:
    monkeypatch.setattr(session, "engine", create_engine("sqlite://"))
    assert session.check_connection() is True


def test_check_connection_is_false_and_logs_when_the_database_is_down(monkeypatch, caplog) -> None:
    """With MYSQL_PORT=1 nothing listens: the health check answers False instead of raising."""
    monkeypatch.setattr(session, "engine", create_engine("sqlite:////nonexistent/dir/db.sqlite"))
    assert session.check_connection() is False
    assert "health-check failed" in caplog.text
