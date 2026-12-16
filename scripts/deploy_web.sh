#!/usr/bin/env bash
# Install a built React app (web/dist, a folder or a .zip) as a new release and switch to it.
#
#   scripts/deploy_web.sh [--dry-run] [--name NAME] [--] <dist folder | dist .zip>
#
# Releases live in ${NSE_WEB_ROOT:-/srv/nse-web}/releases/<UTC timestamp>-<name>; nginx serves
# the symlink ${NSE_WEB_ROOT}/current. The switch is atomic and needs no nginx reload. The newest
# 3 releases are kept, plus the live one and the previous one (the rollback target). The name
# defaults to the folder or zip name; --name sets it (for example a short commit id).
# --dry-run checks the input and prints the plan, and changes nothing.
set -euo pipefail

KEEP=3
DRY_RUN=0
SRC=""
NAME=""
STAGING=""

usage_text() {
    echo "usage: $0 [--dry-run] [--name NAME] [--] <dist folder | dist .zip>"
}

usage() {
    usage_text >&2
    exit 2
}

die() {
    echo "refused: $*" >&2
    exit 1
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run) DRY_RUN=1 ;;
        -h | --help) usage_text; exit 0 ;;
        --name)
            [[ $# -ge 2 ]] || usage
            NAME="$2"
            shift
            ;;
        --)
            shift
            [[ $# -eq 1 && -z "$SRC" ]] || usage
            SRC="$1"
            break
            ;;
        -*) usage ;;
        *) [[ -z "$SRC" ]] || usage; SRC="$1" ;;
    esac
    shift
done
[[ -n "$SRC" ]] || usage
[[ -e "$SRC" ]] || die "$SRC does not exist"

ROOT="$(realpath -m "${NSE_WEB_ROOT:-/srv/nse-web}")"
SCRATCH="$(mktemp -d)"
cleanup() {
    rm -rf "$SCRATCH"
    # A half-copied release must never stay behind.
    if [[ -n "$STAGING" ]]; then
        rm -rf "$STAGING"
    fi
}
trap cleanup EXIT

# Find the folder that holds index.html: the input itself, or the unpacked zip.
DEFAULT_NAME=""
if [[ -d "$SRC" ]]; then
    # Follow a symlinked input folder (for example "latest") to the real one, and name the
    # release after the real folder. Links inside it are refused below.
    DIST="$(realpath "$SRC")"
    DEFAULT_NAME="$(basename "$DIST")"
elif [[ "${SRC,,}" == *.zip ]]; then
    DEFAULT_NAME="$(basename "$SRC")"
    DEFAULT_NAME="${DEFAULT_NAME%.[zZ][iI][pP]}"
    if command -v unzip > /dev/null 2>&1; then
        unzip -qn "$SRC" -d "$SCRATCH/unzipped" < /dev/null
    else
        python3 -m zipfile -e "$SRC" "$SCRATCH/unzipped"
    fi
    DIST="$SCRATCH/unzipped"
    # A zip made from the folder itself has one top-level folder.
    if [[ ! -f "$DIST/index.html" ]]; then
        mapfile -t TOP < <(find "$DIST" -mindepth 1 -maxdepth 1)
        if [[ ${#TOP[@]} -eq 1 && -d "${TOP[0]}" ]]; then
            DIST="${TOP[0]}"
        fi
    fi
else
    die "$SRC is neither a folder nor a .zip"
fi

[[ -f "$DIST/index.html" ]] || die "index.html is missing in $SRC"
[[ -d "$DIST/assets" ]] || die "the assets/ folder is missing in $SRC"
grep -q '/assets/' "$DIST/index.html" || die "index.html does not reference /assets/ (not a Vite build?)"
# A symlink would be served by nginx from outside the release (a zip can carry one).
FIRST_LINK="$(find "$DIST" -type l -print -quit)"
[[ -z "$FIRST_LINK" ]] || die "$SRC contains a symlink: ${FIRST_LINK#"$DIST"/}"

# A release name is used in a path and a command: letters, digits, dot, dash, underscore only.
NAME="$(printf '%s' "${NAME:-$DEFAULT_NAME}" | tr -c 'A-Za-z0-9._-' '-')"
[[ -n "$NAME" && "$NAME" != "." && "$NAME" != ".." ]] || die "the release name is empty"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
RELEASE="$ROOT/releases/$STAMP-$NAME"
PREVIOUS=""
if [[ -L "$ROOT/current" ]]; then
    PREVIOUS="$(readlink -f "$ROOT/current")"
elif [[ -e "$ROOT/current" ]]; then
    die "$ROOT/current exists and is not a symlink"
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "dry run: nothing will be changed"
    echo "would copy:    $DIST -> $RELEASE"
    echo "would switch:  $ROOT/current -> $RELEASE"
    echo "would keep:    the newest $KEEP releases, the live one and the previous one"
    echo "previous: ${PREVIOUS:-none}"
    exit 0
fi

command -v flock > /dev/null 2>&1 || die "flock is required (package util-linux)"
mkdir -p "$ROOT/releases"
# One deploy at a time (the lock goes away with the process).
exec 9> "$ROOT/.lock"
flock -n 9 || die "another deploy is running (lock $ROOT/.lock)"
[[ ! -e "$RELEASE" ]] || die "$RELEASE already exists (wait a second and run again)"

# Copy under a hidden name first, so a half-copied release is never listed or served.
STAGING="$ROOT/releases/.incoming-$STAMP-$NAME"
rm -rf "$STAGING"
cp -a "$DIST" "$STAGING"
chmod -R u=rwX,go=rX "$STAGING"
mv "$STAGING" "$RELEASE"
STAGING=""

# Atomic switch: build the new link beside the old one, then rename over it.
ln -sfn "$RELEASE" "$ROOT/current.new"
mv -T "$ROOT/current.new" "$ROOT/current"

# Keep the newest releases (names start with the UTC timestamp). Never remove the live release,
# the previous one (the rollback target) or any folder that is not a release.
mapfile -t ALL < <(find "$ROOT/releases" -mindepth 1 -maxdepth 1 -type d | grep -E '/[0-9]{8}T[^/]*$' | sort || true)
if [[ ${#ALL[@]} -gt $KEEP ]]; then
    for old in "${ALL[@]:0:${#ALL[@]}-KEEP}"; do
        if [[ "$old" != "$RELEASE" && "$old" != "$PREVIOUS" ]]; then
            rm -rf "$old"
        fi
    done
fi

echo "installed: $RELEASE"
echo "current:   $ROOT/current -> $RELEASE"
echo "previous: ${PREVIOUS:-none}"
if [[ -n "$PREVIOUS" && -d "$PREVIOUS" ]]; then
    SUDO=""
    [[ "$(id -u)" -eq 0 ]] || SUDO="sudo "
    echo "rollback:"
    printf '%sln -sfn %q %q && %smv -T %q %q\n' "$SUDO" "$PREVIOUS" "$ROOT/current.new" \
        "$SUDO" "$ROOT/current.new" "$ROOT/current"
fi
