#!/usr/bin/env bash
# The nightly run for the server: update the data, check it, and tell the owner when it failed.
#
#   1. python run_pipeline.py --update
#   2. python run_pipeline.py --data-health   (only when step 1 worked; it exits 1 on a FAIL)
#
# All passed: ping HEALTHCHECK_URL. healthchecks.io emails you when no ping arrives, so it also
# notices a server that is down. A step failed: ping HEALTHCHECK_URL/fail, send a Telegram
# message, and exit with that step's code so systemd marks the run as failed.
# The alert settings come from .env (see .env.example); an empty one is skipped with a note.
# A ping or message that cannot be sent never changes the exit code (issue #173).
set -uo pipefail

# Always work from the project root, wherever the script is started from.
cd "$(dirname "$0")/.."

# Use the project virtualenv when it exists.
if [ -f .venv/bin/activate ]; then
    # shellcheck disable=SC1091
    source .venv/bin/activate
fi

if [ -f .env ]; then
    set -a          # export every variable defined while sourcing
    # shellcheck disable=SC1091
    . ./.env
    set +a
fi

# Send one request. The URL holds secrets (ping id, bot token), so it goes to curl as config on
# stdin instead of the command line, where `ps` would show it to every user on the server.
send() {
    local url="$1"
    shift
    printf 'url = "%s"\n' "$url" | curl -fsS -m 10 --retry 3 -o /dev/null -K - "$@" \
        || echo "WARNING: an alert could not be sent (no internet?)." >&2
}

# $1: "" for success, "/fail" for a failed run.
ping_healthcheck() {
    if [ -z "${HEALTHCHECK_URL:-}" ]; then
        echo "HEALTHCHECK_URL is not set: no healthchecks.io ping."
        return
    fi
    send "${HEALTHCHECK_URL}$1"
}

# $1: the message text (no host names or paths).
tell_telegram() {
    if [ -z "${TELEGRAM_BOT_TOKEN:-}" ] || [ -z "${TELEGRAM_CHAT_ID:-}" ]; then
        echo "TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is not set: no Telegram message."
        return
    fi
    send "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
        --form-string "chat_id=${TELEGRAM_CHAT_ID}" \
        --form-string "text=$1"
}

for step in --update --data-health; do
    echo "Running: python run_pipeline.py $step"
    python run_pipeline.py "$step"
    code=$?
    if [ "$code" -ne 0 ]; then
        echo "FAILED: $step (exit $code)" >&2
        ping_healthcheck "/fail"
        tell_telegram "NSE nightly: $step failed (exit $code)"
        exit "$code"
    fi
done

echo "Nightly run finished: update and data health passed."
ping_healthcheck ""
