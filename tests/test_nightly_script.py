"""Tests for scripts/nightly_update.sh: update, data health, alerts, real exit code (issue #173)."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

from config.settings import PROJECT_ROOT

ALERT_SETTINGS = ("HEALTHCHECK_URL", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")

# The fake python fails the step named in its arguments with the exit code the test asks for.
FAKE_PYTHON = """#!/bin/sh
echo "python $@" >> "$CALL_LOG"
case "$*" in
  *--update*) exit ${FAKE_UPDATE_EXIT:-0} ;;
  *--data-health*) exit ${FAKE_HEALTH_EXIT:-0} ;;
esac
"""
# The script hands curl its URL as config on stdin (``-K -``), so tokens never show in `ps`;
# the fake curl records that config on the same log line.
FAKE_CURL = """#!/bin/sh
config=""
case "$*" in *"-K -"*) config=$(cat) ;; esac
echo "curl $@ $config" >> "$CALL_LOG"
exit ${FAKE_CURL_EXIT:-0}
"""


def _make_fake_project(tmp_path: Path) -> tuple[Path, Path]:
    """A throwaway project folder holding the real script, fake python and fake curl, no .env."""
    (tmp_path / "scripts").mkdir()
    script = tmp_path / "scripts" / "nightly_update.sh"
    shutil.copy(PROJECT_ROOT / "scripts" / "nightly_update.sh", script)
    script.chmod(script.stat().st_mode | stat.S_IXUSR)

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("python", FAKE_PYTHON), ("curl", FAKE_CURL)):
        fake = bin_dir / name
        fake.write_text(body)
        fake.chmod(0o755)
    return script, bin_dir


def _run(tmp_path: Path, **settings: str) -> tuple[subprocess.CompletedProcess, list[str]]:
    """Run the script with fake programs; ``settings`` become environment variables."""
    script, bin_dir = _make_fake_project(tmp_path)
    log = tmp_path / "calls.log"
    log.touch()
    env = {k: v for k, v in os.environ.items() if k not in ALERT_SETTINGS}
    env.update(PATH=f"{bin_dir}:{os.environ['PATH']}", CALL_LOG=str(log), **settings)
    proc = subprocess.run(
        ["bash", str(script)], capture_output=True, text=True, env=env, check=False
    )
    return proc, log.read_text().splitlines()


ALL_ALERTS = {
    "HEALTHCHECK_URL": "https://hc.example/abc",
    "TELEGRAM_BOT_TOKEN": "123:tok",
    "TELEGRAM_CHAT_ID": "42",
}


def test_success_pings_healthcheck_and_exits_0(tmp_path: Path) -> None:
    proc, calls = _run(tmp_path, **ALL_ALERTS)
    assert calls[:2] == ["python run_pipeline.py --update", "python run_pipeline.py --data-health"]
    curl_calls = [c for c in calls if c.startswith("curl")]
    assert len(curl_calls) == 1  # no Telegram message when all is well
    assert curl_calls[0].endswith('url = "https://hc.example/abc"')
    assert "https://hc.example" not in curl_calls[0].split(" url = ")[0]  # not on the command line
    assert proc.returncode == 0


def test_update_failure_skips_health_alerts_and_keeps_exit_code(tmp_path: Path) -> None:
    proc, calls = _run(tmp_path, FAKE_UPDATE_EXIT="3", **ALL_ALERTS)
    # No health check of data the failed update left stale: it would only add noise.
    assert "python run_pipeline.py --data-health" not in calls
    curl_calls = [c for c in calls if c.startswith("curl")]
    assert any(c.endswith('url = "https://hc.example/abc/fail"') for c in curl_calls)
    telegram = [c for c in curl_calls if "api.telegram.org" in c]
    assert len(telegram) == 1
    assert "--update failed (exit 3)" in telegram[0]
    assert "123:tok" not in telegram[0].split(" url = ")[0]  # token off the command line
    assert proc.returncode == 3


def test_health_fail_alerts_with_step_name(tmp_path: Path) -> None:
    proc, calls = _run(tmp_path, FAKE_HEALTH_EXIT="1", **ALL_ALERTS)
    curl_calls = [c for c in calls if c.startswith("curl")]
    assert any(c.endswith('/fail"') for c in curl_calls)
    assert any("--data-health failed (exit 1)" in c for c in curl_calls)
    assert proc.returncode == 1


def test_no_alert_settings_still_returns_failure_code(tmp_path: Path) -> None:
    proc, calls = _run(tmp_path, FAKE_UPDATE_EXIT="2")
    assert not [c for c in calls if c.startswith("curl")]
    assert "HEALTHCHECK_URL" in proc.stdout  # says which alert was skipped
    assert proc.returncode == 2


def test_failed_ping_does_not_change_success(tmp_path: Path) -> None:
    # No internet for the ping must not turn a good night into a failed systemd run.
    proc, _ = _run(tmp_path, FAKE_CURL_EXIT="7", **ALL_ALERTS)
    assert proc.returncode == 0
