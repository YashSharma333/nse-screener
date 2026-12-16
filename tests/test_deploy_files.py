"""Checks on the files in deploy/ that no server is needed for (nothing here runs nginx or systemd)."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from config.settings import PROJECT_ROOT, SCAN_TIME_LIMIT_SECONDS

DEPLOY = PROJECT_ROOT / "deploy"
SYSTEMD = DEPLOY / "systemd"
NGINX_EXAMPLE = DEPLOY / "nginx" / "site.conf.example"
MEMORY_KEYS = (
    "TimeoutStopSec",
    "MemoryLow",
    "MemoryHigh",
    "MemoryMax",
    "Environment=MALLOC_ARENA_MAX",
    "Environment=ARROW_DEFAULT_MEMORY_POOL",
)


def _memory_lines(path: Path) -> list[str]:
    lines = [ln.strip() for ln in path.read_text().splitlines()]
    return sorted(ln for ln in lines if ln.startswith(MEMORY_KEYS))


def test_api_override_has_the_same_memory_lines_as_the_dashboard() -> None:
    dashboard = _memory_lines(SYSTEMD / "nse-dashboard.service.d" / "override.conf")
    api = _memory_lines(SYSTEMD / "nse-api.service.d" / "override.conf")
    assert len(dashboard) == len(MEMORY_KEYS)  # the check itself must not go quiet
    assert api == dashboard


def test_api_override_says_how_to_undo() -> None:
    text = (SYSTEMD / "nse-api.service.d" / "override.conf").read_text()
    assert "# Undo:" in text


def test_api_unit_binds_only_to_localhost() -> None:
    text = (SYSTEMD / "nse-api.service").read_text()
    exec_line = next(ln for ln in text.splitlines() if ln.startswith("ExecStart="))
    assert "--host 127.0.0.1" in exec_line
    assert "--port 8000" in exec_line
    assert "--workers 1" in exec_line
    assert "0.0.0.0" not in text
    assert "User=nse" in text
    assert "mysql" not in text.lower()  # the API never uses MySQL
    assert "Restart=always" in text
    assert "RestartSec=5" in text


def test_dashboard_unit_serves_under_classic() -> None:
    text = (SYSTEMD / "nse-dashboard.service").read_text()
    assert "--server.baseUrlPath classic" in text


# --- a small nginx reader: enough for the example file, not a full parser ---


@dataclass
class Block:
    name: str  # for example "server" or "location = /robots.txt"
    directives: list[str] = field(default_factory=list)
    children: list[Block] = field(default_factory=list)

    def has(self, prefix: str) -> bool:
        return any(d == prefix or d.startswith(prefix + " ") for d in self.directives)

    def value(self, key: str) -> str | None:
        for d in self.directives:
            if d.startswith(key + " "):
                return d[len(key) :].strip()
        return None

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()


def parse_nginx(text: str) -> Block:
    text = re.sub(r"#[^\n]*", "", text)
    root = Block("root")
    stack = [root]
    buf = ""
    in_quote = False
    for ch in text:
        if ch == '"':
            in_quote = not in_quote
        if not in_quote and ch in "{};":
            stmt = " ".join(buf.split())
            buf = ""
            if ch == "{":
                block = Block(stmt)
                stack[-1].children.append(block)
                stack.append(block)
            elif ch == "}":
                stack.pop()
            elif stmt:
                stack[-1].directives.append(stmt)
        else:
            buf += ch
    assert len(stack) == 1, "unbalanced braces in the nginx example"
    return root


def _servers() -> list[Block]:
    root = parse_nginx(NGINX_EXAMPLE.read_text())
    return [b for b in root.children if b.name == "server"]


def _locations(server: Block) -> list[Block]:
    return [b for b in server.children if b.name.startswith("location")]


def test_nginx_reader_handles_quotes_and_comments() -> None:
    root = parse_nginx('# x { }\nserver { return 200 "a;b{c"; location / { root /x; } }')
    server = root.children[0]
    assert server.directives == ['return 200 "a;b{c"']
    assert server.children[0].directives == ["root /x"]


def test_every_serving_server_block_has_a_login() -> None:
    serving = [s for s in _servers() if any(b.has("proxy_pass") or b.has("root") for b in s.walk())]
    assert serving, "the example has no server block that serves anything"
    for server in serving:
        assert server.has("auth_basic"), "auth_basic must be set at server level"
        assert server.value("auth_basic") != "off"
        assert server.has("auth_basic_user_file")
        assert server.value("auth_basic_user_file") == "/etc/nginx/.htpasswd-nse"


def test_only_robots_txt_is_open() -> None:
    for server in _servers():
        for loc in _locations(server):
            off = loc.value("auth_basic") == "off"
            if loc.name == "location = /robots.txt":
                assert off, "robots.txt must be reachable without a login"
            else:
                assert not off, f"{loc.name} must not turn the login off"
    names = [loc.name for s in _servers() for loc in _locations(s)]
    assert "location = /robots.txt" in names


def test_nginx_example_has_no_password_or_hash() -> None:
    text = NGINX_EXAMPLE.read_text()
    assert not re.search(r"\$(2[abxy]|apr1|1|5|6)\$[./A-Za-z0-9]{6,}", text)
    assert not re.search(r"\{(SHA|SSHA)\}", text)
    assert not re.search(r"^\s*\w+:\$", text, re.MULTILINE)
    assert not re.search(r"password\s*[:=]", text, re.IGNORECASE)


def test_api_proxy_waits_longer_than_a_scan_may_run() -> None:
    locations = [loc for s in _servers() for loc in _locations(s) if loc.name == "location /api/"]
    assert len(locations) == 1
    api = locations[0]
    assert api.value("proxy_pass") == "http://127.0.0.1:8000"
    timeout = api.value("proxy_read_timeout")
    assert timeout is not None and timeout.isdigit()
    assert int(timeout) > SCAN_TIME_LIMIT_SECONDS
    assert not api.has("proxy_set_header Upgrade $http_upgrade")  # no WebSocket on the API


def test_streamlit_keeps_its_websocket_under_classic() -> None:
    classic = [loc for s in _servers() for loc in _locations(s) if loc.name == "location /classic/"]
    assert len(classic) == 1
    assert classic[0].value("proxy_pass") == "http://127.0.0.1:8501"
    assert "proxy_set_header Upgrade $http_upgrade" in classic[0].directives


def test_static_app_caching_and_headers() -> None:
    server = next(s for s in _servers() if any(b.has("root") for b in s.walk()))
    assert server.value("root") == "/srv/nse-web/current"
    text = NGINX_EXAMPLE.read_text()
    assert "try_files $uri /index.html" in text
    assets = next(loc for loc in _locations(server) if loc.name == "location /assets/")
    assert any("public, max-age=31536000, immutable" in d for d in assets.directives)
    assert "X-Content-Type-Options" in text and "nosniff" in text
    assert "Referrer-Policy" in text and "same-origin" in text
    assert "no-cache" in text


def test_rate_limits_are_declared() -> None:
    text = NGINX_EXAMPLE.read_text()
    assert len(re.findall(r"^limit_req_zone ", text, re.MULTILINE)) >= 2
    server = next(s for s in _servers() if any(b.has("root") for b in s.walk()))
    scan = next(loc for loc in _locations(server) if loc.name.startswith("location ~ ^/api/(scan"))
    assert scan.has("limit_req")


def test_hsts_is_only_a_comment() -> None:
    code = re.sub(r"#[^\n]*", "", NGINX_EXAMPLE.read_text())
    assert "Strict-Transport-Security" not in code


def test_deploy_web_script_is_valid_bash() -> None:
    script = PROJECT_ROOT / "scripts" / "deploy_web.sh"
    assert subprocess.run(["bash", "-n", str(script)], capture_output=True).returncode == 0


def test_deploy_web_script_passes_shellcheck() -> None:
    if shutil.which("shellcheck") is None:
        pytest.skip("shellcheck is not installed")
    script = PROJECT_ROOT / "scripts" / "deploy_web.sh"
    result = subprocess.run(["shellcheck", str(script)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout
