"""Tests for src/db/session.py."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, make_url, text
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


def test_admin_url_uses_admin_login_when_set(monkeypatch) -> None:
    """Migrations log in as the admin user; the nightly pipeline keeps its own user (issue #173)."""
    monkeypatch.setenv("MYSQL_USER", "nse_app")
    monkeypatch.setenv("MYSQL_PASSWORD", "app_pw")
    monkeypatch.setenv("MYSQL_ADMIN_USER", "nse_admin")
    monkeypatch.setenv("MYSQL_ADMIN_PASSWORD", "admin_pw")

    admin = session.build_database_url(admin=True)
    app = session.build_database_url()

    assert (admin.username, admin.password) == ("nse_admin", "admin_pw")
    assert (app.username, app.password) == ("nse_app", "app_pw")


def test_admin_url_falls_back_to_app_login(monkeypatch) -> None:
    """No admin user in .env (CI, an old laptop setup): migrations use the normal login."""
    monkeypatch.setenv("MYSQL_USER", "someone")
    monkeypatch.setenv("MYSQL_PASSWORD", "pw")
    monkeypatch.delenv("MYSQL_ADMIN_USER", raising=False)
    monkeypatch.delenv("MYSQL_ADMIN_PASSWORD", raising=False)

    url = session.build_database_url(admin=True)

    assert (url.username, url.password) == ("someone", "pw")


def test_migration_url_keeps_special_characters(monkeypatch) -> None:
    """migrations/env.py renders the admin URL as text; a password with @ / : must survive."""
    monkeypatch.setenv("MYSQL_ADMIN_USER", "nse_admin")
    monkeypatch.setenv("MYSQL_ADMIN_PASSWORD", "p@ss:w/rd")

    text_url = session.build_database_url(admin=True).render_as_string(hide_password=False)

    assert make_url(text_url).password == "p@ss:w/rd"
    env_py = (PROJECT_ROOT / "migrations" / "env.py").read_text()
    assert "build_database_url(admin=True)" in env_py


def test_env_example_does_not_use_root() -> None:
    """The example settings must not teach running the pipeline as the MySQL root user."""
    lines = (PROJECT_ROOT / ".env.example").read_text().splitlines()
    settings_lines = dict(line.split("=", 1) for line in lines if "=" in line and line[0] != "#")
    assert settings_lines["MYSQL_USER"] not in {"", "root"}
    assert "MYSQL_ADMIN_USER" in settings_lines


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
    """A database that cannot be opened: the health check answers False instead of raising."""
    monkeypatch.setattr(session, "engine", create_engine("sqlite:////nonexistent/dir/db.sqlite"))
    assert session.check_connection() is False
    assert "health-check failed" in caplog.text
