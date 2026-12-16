"""scripts/deploy_web.sh against a temporary web root (nothing outside tmp_path is touched)."""

from __future__ import annotations

import os
import subprocess
import zipfile
from pathlib import Path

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


def test_missing_argument_and_missing_path_are_refused(tmp_path: Path) -> None:
    assert run(tmp_path / "web").returncode != 0
    assert run(tmp_path / "web", str(tmp_path / "nope")).returncode != 0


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


def test_second_install_reports_the_previous_release_and_rollback(tmp_path: Path) -> None:
    web = tmp_path / "web"
    run(web, str(make_dist(tmp_path, "one")))
    previous = (web / "current").resolve()
    result = run(web, str(make_dist(tmp_path, "two")))
    assert result.returncode == 0, result.stderr
    assert f"previous: {previous}" in result.stdout
    assert f"ln -sfn {previous} {web}/current.new && mv -T {web}/current.new {web}/current" in (
        result.stdout
    )
    assert (web / "current").resolve() != previous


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
