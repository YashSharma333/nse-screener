"""scripts/deploy_web.sh against a temporary web root (nothing outside tmp_path is touched)."""

from __future__ import annotations

import fcntl
import os
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from config.settings import PROJECT_ROOT

SCRIPT = PROJECT_ROOT / "scripts" / "deploy_web.sh"


def make_dist(root: Path, name: str = "dist", *, index: bool = True, assets: bool = True) -> Path:
    dist = root / name
    dist.mkdir(parents=True)
    if index:
        (dist / "index.html").write_text('<script src="/assets/app-abc.js"></script>')
    if assets:
        (dist / "assets").mkdir()
        (dist / "assets" / "app-abc.js").write_text("console.log(1)")
    return dist


def run(web_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "NSE_WEB_ROOT": str(web_root)}
    return subprocess.run(
        ["bash", str(SCRIPT), *args], capture_output=True, text=True, env=env, check=False
    )


def releases(web_root: Path) -> list[str]:
    folder = web_root / "releases"
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def test_good_dist_is_installed_and_current_points_at_it(tmp_path: Path) -> None:
    dist = make_dist(tmp_path)
    web = tmp_path / "web"
    result = run(web, str(dist))
    assert result.returncode == 0, result.stderr
    current = web / "current"
    assert current.is_symlink()
    target = current.resolve()
    assert target.parent == (web / "releases").resolve()
    assert target.name.endswith("-dist")
    assert (target / "index.html").exists()
    assert (target / "assets" / "app-abc.js").exists()


def test_zip_is_installed(tmp_path: Path) -> None:
    dist = make_dist(tmp_path)
    archive = tmp_path / "web-dist.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for f in dist.rglob("*"):
            z.write(f, f.relative_to(dist))
    web = tmp_path / "web"
    result = run(web, str(archive))
    assert result.returncode == 0, result.stderr
    assert (web / "current" / "index.html").exists()
    assert releases(web)[0].endswith("-web-dist")


def test_missing_index_html_is_refused(tmp_path: Path) -> None:
    dist = make_dist(tmp_path, index=False)
    web = tmp_path / "web"
    result = run(web, str(dist))
    assert result.returncode != 0
    assert "index.html" in result.stderr
    assert not (web / "current").exists()
    assert releases(web) == []


def test_missing_assets_folder_is_refused(tmp_path: Path) -> None:
    dist = make_dist(tmp_path, assets=False)
    result = run(tmp_path / "web", str(dist))
    assert result.returncode != 0
    assert "assets" in result.stderr


def test_index_that_does_not_use_assets_is_refused(tmp_path: Path) -> None:
    dist = make_dist(tmp_path)
    (dist / "index.html").write_text("<html>hello</html>")
    result = run(tmp_path / "web", str(dist))
    assert result.returncode != 0
    assert "/assets/" in result.stderr


def test_missing_argument_is_a_usage_error(tmp_path: Path) -> None:
    result = run(tmp_path / "web")
    assert result.returncode == 2
    assert "usage:" in result.stderr


def test_missing_path_is_refused(tmp_path: Path) -> None:
    result = run(tmp_path / "web", str(tmp_path / "nope"))
    assert result.returncode == 1
    assert "does not exist" in result.stderr


def test_help_exits_zero(tmp_path: Path) -> None:
    result = run(tmp_path / "web", "--help")
    assert result.returncode == 0
    assert "usage:" in result.stdout


def test_only_the_newest_three_releases_are_kept(tmp_path: Path) -> None:
    web = tmp_path / "web"
    for i in range(4):
        dist = make_dist(tmp_path, f"build{i}")
        result = run(web, str(dist))
        assert result.returncode == 0, result.stderr
        if i == 0:
            first = releases(web)[0]
    names = releases(web)
    assert len(names) == 3
    assert first not in names
    assert (web / "current").resolve().name in names


def rollback_line(stdout: str) -> str:
    lines = stdout.splitlines()
    return lines[lines.index("rollback:") + 1]


def test_second_install_reports_the_previous_release_and_rollback(tmp_path: Path) -> None:
    web = tmp_path / "web"
    run(web, str(make_dist(tmp_path, "one")))
    previous = (web / "current").resolve()
    result = run(web, str(make_dist(tmp_path, "two")))
    assert result.returncode == 0, result.stderr
    assert f"previous: {previous}" in result.stdout
    line = rollback_line(result.stdout)
    assert line.startswith("sudo ") == (os.geteuid() != 0)
    assert "current.new" in line
    assert (web / "current").resolve() != previous


def test_the_printed_rollback_line_works(tmp_path: Path) -> None:
    web = tmp_path / "we b"  # a space: the line must be quoted
    run(web, str(make_dist(tmp_path, "one")))
    previous = (web / "current").resolve()
    result = run(web, str(make_dist(tmp_path, "two")))
    line = rollback_line(result.stdout).replace("sudo ", "")
    assert (web / "current").resolve() != previous
    done = subprocess.run(["bash", "-c", line], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert (web / "current").resolve() == previous


def test_dry_run_changes_nothing(tmp_path: Path) -> None:
    dist = make_dist(tmp_path)
    web = tmp_path / "web"
    result = run(web, "--dry-run", str(dist))
    assert result.returncode == 0, result.stderr
    assert "dry run" in result.stdout.lower()
    assert not web.exists()


def test_dry_run_leaves_an_existing_install_alone(tmp_path: Path) -> None:
    web = tmp_path / "web"
    run(web, str(make_dist(tmp_path, "one")))
    before = (web / "current").resolve()
    run(web, "--dry-run", str(make_dist(tmp_path, "two")))
    assert (web / "current").resolve() == before
    assert len(releases(web)) == 1


def make_zip(path: Path, files: dict[str, str], links: dict[str, str] | None = None) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
        for name, target in (links or {}).items():
            info = zipfile.ZipInfo(name)
            info.external_attr = (0o120777 << 16) | 0x20  # a symlink
            z.writestr(info, target)
    return path


GOOD_FILES = {"index.html": '<script src="/assets/a.js"></script>', "assets/a.js": "1"}


def test_symlink_in_a_folder_is_refused(tmp_path: Path) -> None:
    dist = make_dist(tmp_path)
    (dist / "assets" / "evil.js").symlink_to("/etc/passwd")
    web = tmp_path / "web"
    result = run(web, str(dist))
    assert result.returncode == 1
    assert "symlink" in result.stderr and "evil.js" in result.stderr
    assert not (web / "current").exists()


@pytest.mark.skipif(shutil.which("unzip") is None, reason="unzip is not installed")
def test_symlink_in_a_zip_is_refused(tmp_path: Path) -> None:
    archive = make_zip(tmp_path / "d.zip", GOOD_FILES, {"assets/evil.js": "/etc/passwd"})
    web = tmp_path / "web"
    result = run(web, str(archive))
    assert result.returncode == 1
    assert "symlink" in result.stderr and "evil.js" in result.stderr
    assert not (web / "current").exists()


def test_current_as_a_real_directory_is_refused(tmp_path: Path) -> None:
    web = tmp_path / "web"
    (web / "current").mkdir(parents=True)
    result = run(web, str(make_dist(tmp_path)))
    assert result.returncode == 1
    assert "not a symlink" in result.stderr
    assert releases(web) == []


def test_prune_keeps_the_live_release_and_the_previous_one(tmp_path: Path) -> None:
    web = tmp_path / "web"
    for i in range(3):
        run(web, str(make_dist(tmp_path, f"b{i}")))
    names = releases(web)
    # Roll back to the oldest, then deploy a fourth: the oldest (live) and the newest stay.
    (web / "current").unlink()
    (web / "current").symlink_to(web / "releases" / names[0])
    run(web, str(make_dist(tmp_path, "b3")))
    after = releases(web)
    assert names[0] in after  # the previous release, the rollback target
    assert any(n.endswith("-b3") for n in after)
    assert (web / "current").resolve().name.endswith("-b3")


def test_folders_that_are_not_releases_are_never_pruned(tmp_path: Path) -> None:
    web = tmp_path / "web"
    (web / "releases" / "keepme").mkdir(parents=True)
    for i in range(5):
        run(web, str(make_dist(tmp_path, f"b{i}")))
    assert "keepme" in releases(web)


@pytest.mark.skipif(shutil.which("unzip") is None, reason="unzip is not installed")
def test_zip_with_one_top_level_folder(tmp_path: Path) -> None:
    archive = make_zip(tmp_path / "d.ZIP", {f"dist/{k}": v for k, v in GOOD_FILES.items()})
    web = tmp_path / "web"
    result = run(web, str(archive))
    assert result.returncode == 0, result.stderr
    assert (web / "current" / "index.html").exists()
    assert releases(web)[0].endswith("-d")  # the upper-case .ZIP is stripped from the name


@pytest.mark.skipif(shutil.which("unzip") is None, reason="unzip is not installed")
def test_dry_run_on_a_zip_changes_nothing(tmp_path: Path) -> None:
    archive = make_zip(tmp_path / "d.zip", GOOD_FILES)
    web = tmp_path / "web"
    result = run(web, "--dry-run", str(archive))
    assert result.returncode == 0, result.stderr
    assert not web.exists()


def test_name_with_a_space_is_made_safe(tmp_path: Path) -> None:
    web = tmp_path / "web"
    dist = make_dist(tmp_path, "my dist")
    result = run(web, str(dist))
    assert result.returncode == 0, result.stderr
    assert releases(web)[0].endswith("-my-dist")


def test_name_option_and_double_dash(tmp_path: Path) -> None:
    web = tmp_path / "web"
    dist = make_dist(tmp_path, "-odd")
    result = run(web, "--name", "abc1234", "--", str(dist))
    assert result.returncode == 0, result.stderr
    assert releases(web)[0].endswith("-abc1234")


def test_relative_web_root_works(tmp_path: Path) -> None:
    dist = make_dist(tmp_path)
    env = {**os.environ, "NSE_WEB_ROOT": "rel-web"}
    result = subprocess.run(
        ["bash", str(SCRIPT), str(dist)],
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "rel-web" / "current").resolve().is_dir()
    assert str(tmp_path / "rel-web") in result.stdout  # printed as an absolute path


@pytest.mark.skipif(shutil.which("flock") is None, reason="flock is not installed")
def test_a_second_deploy_at_the_same_time_is_refused(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    with (web / ".lock").open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        result = run(web, str(make_dist(tmp_path)))
    assert result.returncode == 1
    assert "another deploy" in result.stderr
    assert releases(web) == []


def test_a_failed_copy_leaves_no_staging_folder(tmp_path: Path) -> None:
    web = tmp_path / "web"
    dist = make_dist(tmp_path)
    (dist / "assets" / "locked.js").write_text("x")
    (dist / "assets" / "locked.js").chmod(0)
    try:
        result = run(web, str(dist))
    finally:
        (dist / "assets" / "locked.js").chmod(0o644)
    if os.geteuid() == 0:
        pytest.skip("root can read anything")
    assert result.returncode != 0
    assert not (web / "current").exists()
    assert [p.name for p in (web / "releases").iterdir()] == []


def test_a_symlinked_input_folder_is_followed_to_the_real_one(tmp_path: Path) -> None:
    dist = make_dist(tmp_path)
    link = tmp_path / "latest"
    link.symlink_to(dist)
    web = tmp_path / "web"
    result = run(web, str(link))
    assert result.returncode == 0, result.stderr
    release = (web / "current").resolve()
    assert (release / "index.html").exists()
    assert not any(p.is_symlink() for p in release.rglob("*"))
    assert release.name.endswith("-dist")  # named after the real folder


def test_flock_is_required(tmp_path: Path) -> None:
    tools = tmp_path / "bin"
    tools.mkdir()
    needed = (
        "basename",
        "dirname",
        "mktemp",
        "realpath",
        "find",
        "grep",
        "sort",
        "date",
        "cp",
        "chmod",
        "mv",
        "ln",
        "id",
        "readlink",
        "rm",
        "tr",
        "unzip",
        "cat",
        "mkdir",
        "head",
        "python3",
        "bash",
        "env",
    )
    for name in needed:
        found = shutil.which(name)
        if found:
            (tools / name).symlink_to(found)
    assert not (tools / "flock").exists()
    dist = make_dist(tmp_path)
    web = tmp_path / "web"
    result = subprocess.run(
        ["/bin/bash", str(SCRIPT), str(dist)],
        capture_output=True,
        text=True,
        env={"PATH": str(tools), "NSE_WEB_ROOT": str(web)},
        check=False,
    )
    assert result.returncode == 1
    assert "flock is required" in result.stderr
    assert not web.exists()
