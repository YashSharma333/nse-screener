#!/usr/bin/env bash
# Install a built React app (web/dist, a folder or a .zip) as a new release and switch to it.
#
#   scripts/deploy_web.sh [--dry-run] <dist folder | dist .zip>
#
# Releases live in ${NSE_WEB_ROOT:-/srv/nse-web}/releases/<UTC timestamp>-<name>; nginx serves
# the symlink ${NSE_WEB_ROOT}/current. The switch is atomic and needs no nginx reload. The newest
# 3 releases are kept. --dry-run checks the input and prints the plan, and changes nothing.
set -euo pipefail

KEEP=3
DRY_RUN=0
SRC=""

usage() {
    echo "usage: $0 [--dry-run] <dist folder | dist .zip>" >&2
    exit 2
}

die() {
    echo "refused: $*" >&2
    exit 1
}

for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY_RUN=1 ;;
        -h | --help) usage ;;
        -*) usage ;;
        *) [[ -z "$SRC" ]] || usage; SRC="$arg" ;;
    esac
done
[[ -n "$SRC" ]] || usage
[[ -e "$SRC" ]] || die "$SRC does not exist"

ROOT="${NSE_WEB_ROOT:-/srv/nse-web}"
SCRATCH="$(mktemp -d)"
trap 'rm -rf "$SCRATCH"' EXIT

# Find the folder that holds index.html: the input itself, or the unpacked zip.
if [[ -d "$SRC" ]]; then
    NAME="$(basename "$(cd "$SRC" && pwd)")"
    DIST="$SRC"
elif [[ "$SRC" == *.zip ]]; then
    NAME="$(basename "$SRC" .zip)"
    if command -v unzip > /dev/null 2>&1; then
        unzip -q "$SRC" -d "$SCRATCH/unzipped"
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
# A release name is used in a path and a command: letters, digits, dot, dash, underscore only.
NAME="$(printf '%s' "$NAME" | tr -c 'A-Za-z0-9._-' '-')"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
RELEASE="$ROOT/releases/$STAMP-$NAME"
PREVIOUS=""
if [[ -L "$ROOT/current" ]]; then
    PREVIOUS="$(readlink -f "$ROOT/current")"
elif [[ -e "$ROOT/current" ]]; then
    die "$ROOT/current exists and is not a symlink"
fi
[[ ! -e "$RELEASE" ]] || die "$RELEASE already exists (wait a second and run again)"

if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "dry run: nothing will be changed"
    echo "would copy:    $DIST -> $RELEASE"
    echo "would switch:  $ROOT/current -> $RELEASE"
    echo "would keep:    the newest $KEEP releases in $ROOT/releases"
    echo "previous: ${PREVIOUS:-none}"
    exit 0
fi

mkdir -p "$ROOT/releases"
# Copy under a hidden name first, so a half-copied release is never listed or served.
STAGING="$ROOT/releases/.incoming-$STAMP-$NAME"
rm -rf "$STAGING"
cp -a "$DIST" "$STAGING"
chmod -R u=rwX,go=rX "$STAGING"
mv "$STAGING" "$RELEASE"

# Atomic switch: build the new link beside the old one, then rename over it.
ln -sfn "$RELEASE" "$ROOT/current.new"
mv -T "$ROOT/current.new" "$ROOT/current"

# Keep the newest releases (names start with the UTC timestamp); never remove the live one.
mapfile -t ALL < <(find "$ROOT/releases" -mindepth 1 -maxdepth 1 -type d ! -name '.*' | sort)
if [[ ${#ALL[@]} -gt $KEEP ]]; then
    for old in "${ALL[@]:0:${#ALL[@]}-KEEP}"; do
        [[ "$old" == "$RELEASE" ]] || rm -rf "$old"
    done
fi

echo "installed: $RELEASE"
echo "current:   $ROOT/current -> $RELEASE"
echo "previous: ${PREVIOUS:-none}"
if [[ -n "$PREVIOUS" && -d "$PREVIOUS" ]]; then
    echo "rollback:"
    echo "ln -sfn $PREVIOUS $ROOT/current.new && mv -T $ROOT/current.new $ROOT/current"
fi
