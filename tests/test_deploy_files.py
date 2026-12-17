"""Checks on the files in deploy/ that need no server (nothing here runs nginx or systemd)."""

from __future__ import annotations

import ipaddress
import re
import shutil
import subprocess
from dataclasses import dataclass, field

import pytest

from config.settings import PROJECT_ROOT, SCAN_TIME_LIMIT_SECONDS

DEPLOY = PROJECT_ROOT / "deploy"
SYSTEMD = DEPLOY / "systemd"
NGINX_EXAMPLE = DEPLOY / "nginx" / "site.conf.example"
CLOUDFLARE_REAL_IP = DEPLOY / "nginx" / "cloudflare-real-ip.conf"
MEMORY_KEYS = (
    "TimeoutStopSec",
    "MemoryLow",
    "MemoryHigh",
    "MemoryMax",
    "Environment=MALLOC_ARENA_MAX",
    "Environment=ARROW_DEFAULT_MEMORY_POOL",
)


def test_api_override_has_the_expected_memory_lines() -> None:
    path = SYSTEMD / "nse-api.service.d" / "override.conf"
    lines = sorted(ln.strip() for ln in path.read_text().splitlines() if ln.startswith(MEMORY_KEYS))
    assert lines == [
        "Environment=ARROW_DEFAULT_MEMORY_POOL=system",
        "Environment=MALLOC_ARENA_MAX=2",
        "MemoryHigh=400M",
        "MemoryLow=150M",
        "MemoryMax=650M",
        "TimeoutStopSec=10",
    ]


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


def _strip_comments(text: str) -> str:
    """Remove # comments, but not a # inside a quoted string."""
    out: list[str] = []
    in_quote = False
    in_comment = False
    for ch in text:
        if in_comment:
            if ch == "\n":
                in_comment = False
                out.append(ch)
            continue
        if ch == '"':
            in_quote = not in_quote
        if ch == "#" and not in_quote:
            in_comment = True
            continue
        out.append(ch)
    return "".join(out)


def parse_nginx(text: str) -> Block:
    root = Block("root")
    stack = [root]
    buf = ""
    in_quote = False
    for ch in _strip_comments(text):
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


def _root() -> Block:
    return parse_nginx(NGINX_EXAMPLE.read_text())


def _servers() -> list[Block]:
    return [b for b in _root().children if b.name == "server"]


def _locations(server: Block) -> list[Block]:
    """Every location of the server, including ones nested inside another location."""
    return [b for b in server.walk() if b.name.startswith("location")]


def _all_locations() -> list[tuple[Block, Block]]:
    return [(s, loc) for s in _servers() for loc in _locations(s)]


def _location(name: str) -> Block:
    found = [loc for _, loc in _all_locations() if loc.name == name]
    assert len(found) == 1, f"expected exactly one {name!r}"
    return found[0]


def _serving_server() -> Block:
    return next(s for s in _servers() if any(b.has("root") for b in s.walk()))


def test_nginx_reader_handles_quotes_and_comments() -> None:
    root = parse_nginx('# x { }\nserver { return 200 "a;b{c"; location / { root /x; } }')
    server = root.children[0]
    assert server.directives == ['return 200 "a;b{c"']
    assert server.children[0].directives == ["root /x"]


def test_nginx_reader_keeps_a_hash_inside_quotes() -> None:
    root = parse_nginx('server { add_header X "a # b"; # a comment\n return 200 "#1"; }')
    assert root.children[0].directives == ['add_header X "a # b"', 'return 200 "#1"']


def test_nginx_reader_finds_nested_locations() -> None:
    root = parse_nginx("server { location /a/ { location /a/b/ { return 204; } } }")
    names = [b.name for b in root.children[0].walk() if b.name.startswith("location")]
    assert names == ["location /a/", "location /a/b/"]
    assert [b.name for b in _locations(root.children[0])] == names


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
        if any(b.has("proxy_pass") or b.has("root") for b in server.walk()):
            assert server.value("auth_basic") != "off", "the login must not be off server-wide"
    for _, loc in _all_locations():
        off = loc.value("auth_basic") == "off"
        if loc.name == "location = /robots.txt":
            assert off, "robots.txt must be reachable without a login"
        else:
            assert not off, f"{loc.name} must not turn the login off"
    assert "location = /robots.txt" in [loc.name for _, loc in _all_locations()]


def test_nginx_example_has_no_password_or_hash() -> None:
    text = NGINX_EXAMPLE.read_text()
    assert not re.search(r"\$(2[abxy]|apr1|1|5|6)\$[./A-Za-z0-9]{6,}", text)
    assert not re.search(r"\{(SHA|SSHA)\}", text)
    assert not re.search(r"^\s*\w+:\$", text, re.MULTILINE)
    assert not re.search(r"password\s*[:=]", text, re.IGNORECASE)


def test_every_proxy_to_the_api_waits_longer_than_a_scan_may_run() -> None:
    api = [loc for _, loc in _all_locations() if loc.value("proxy_pass") == "http://127.0.0.1:8000"]
    assert len(api) >= 2, "the prefix and the regex location both proxy to the API"
    for loc in api:
        timeout = loc.value("proxy_read_timeout")
        assert timeout is not None and timeout.isdigit(), loc.name
        assert int(timeout) > SCAN_TIME_LIMIT_SECONDS, loc.name
        assert not loc.has("proxy_set_header Upgrade $http_upgrade")  # no WebSocket on the API


def test_prefix_and_regex_api_locations_send_the_same_headers() -> None:
    prefix = _location("location /api/")
    regex = next(loc for _, loc in _all_locations() if loc.name.startswith("location ~ ^/api/"))

    def headers(loc: Block) -> list[str]:
        return sorted(d for d in loc.directives if d.startswith("proxy_set_header"))

    assert headers(prefix) == headers(regex)
    assert prefix.value("proxy_http_version") == regex.value("proxy_http_version")


def test_streamlit_dashboard_is_gone_from_the_deploy_files() -> None:
    text = NGINX_EXAMPLE.read_text().lower()
    assert "classic" not in text
    assert "8501" not in text
    assert not list(SYSTEMD.glob("nse-dashboard*"))


def test_static_app_serving_rules() -> None:
    server = _serving_server()
    assert server.value("root") == "/srv/nse-web/current"
    assert "try_files $uri /index.html" in _location("location /").directives
    assets = _location("location /assets/")
    assert 'add_header Cache-Control "public, max-age=31536000, immutable" always' in (
        assets.directives
    )
    for name in ("location = /index.html", "location /"):
        assert 'add_header Cache-Control "no-cache" always' in _location(name).directives, name


def test_a_location_with_its_own_add_header_repeats_the_security_headers() -> None:
    """nginx drops the server-level add_header lines in a location that has its own."""
    server = _serving_server()
    wanted = ["X-Content-Type-Options", "Referrer-Policy"]
    if any(d.startswith("add_header X-Robots-Tag") for d in server.directives):
        wanted.append("X-Robots-Tag")
    checked = 0
    for loc in _locations(server):
        added = [d for d in loc.directives if d.startswith("add_header ")]
        if not added:
            continue
        checked += 1
        for header in wanted:
            assert any(f"add_header {header} " in d for d in added), (loc.name, header)
    assert checked >= 3
    for header in wanted:
        assert any(d.startswith(f"add_header {header} ") for d in server.directives), header


def test_rate_limits_are_declared_and_used() -> None:
    root = _root()
    declared = {
        m.group(1) for d in root.directives if (m := re.match(r"limit_req_zone \S+ zone=(\w+):", d))
    }
    assert len(declared) >= 2
    used = set()
    for block in root.walk():
        for d in block.directives:
            if m := re.match(r"limit_req zone=(\w+)", d):
                used.add(m.group(1))
    assert used, "no location uses a rate limit"
    assert used <= declared, f"undeclared zones: {used - declared}"
    scan = next(loc for _, loc in _all_locations() if loc.name.startswith("location ~ ^/api/(scan"))
    assert scan.has("limit_req")


def _real_ip_networks() -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    text = _strip_comments(CLOUDFLARE_REAL_IP.read_text())
    found = re.findall(r"^\s*set_real_ip_from\s+(\S+?);", text, flags=re.MULTILINE)
    return [ipaddress.ip_network(item) for item in found]  # a bad range raises here


def test_the_serving_server_includes_the_cloudflare_real_ip_file() -> None:
    assert "include /etc/nginx/cloudflare-real-ip.conf" in _serving_server().directives


def test_cloudflare_real_ip_trusts_only_cloudflare_sized_ranges() -> None:
    networks = _real_ip_networks()
    assert len(networks) >= 15  # the check itself must not go quiet
    for net in networks:
        # Cloudflare's published ranges are no wider than a /13 (IPv4) or a /29 (IPv6). A wider
        # one, or "all", would let any visitor choose their own address with a header.
        assert net.prefixlen >= (13 if net.version == 4 else 29), net
        assert not (net.is_private or net.is_loopback or net.is_link_local), net


def test_cloudflare_real_ip_reads_only_cf_connecting_ip() -> None:
    text = _strip_comments(CLOUDFLARE_REAL_IP.read_text())
    assert re.findall(r"^\s*real_ip_header\s+(\S+?);", text, flags=re.MULTILINE) == [
        "CF-Connecting-IP"
    ]
    assert "real_ip_recursive on" not in text
    assert "unix:" not in text


def test_rate_limits_count_the_real_address() -> None:
    zones = [d for d in _root().directives if d.startswith("limit_req_zone")]
    assert zones
    assert all(d.startswith("limit_req_zone $binary_remote_addr ") for d in zones)


def test_http2_is_switched_on_with_its_own_directive() -> None:
    # nginx 1.25.1 deprecated "listen ... http2"; the server block says "http2 on;" instead.
    server = _serving_server()
    assert "http2 on" in server.directives
    assert not any(" http2" in d for d in server.directives if d.startswith("listen"))


def test_rate_limited_requests_answer_429() -> None:
    assert _serving_server().value("limit_req_status") == "429"


def test_hsts_is_only_a_comment() -> None:
    code = _strip_comments(NGINX_EXAMPLE.read_text())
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
