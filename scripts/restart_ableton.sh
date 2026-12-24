#!/usr/bin/env bash
set -euo pipefail

# Quits Live, relaunches it, and waits for the bridge to answer.
# WARNING: if Live does not quit within 15 seconds it is force killed, and
# unsaved work is lost. Save first.
# Set ABLETON_APP if your edition has a different application name.
APP="${ABLETON_APP:-Ableton Live 12 Suite}"

echo "[restart] Quitting ${APP}..."
# Try graceful quit first; if it fails (e.g. save dialog cancelled), force kill
osascript -e "tell application \"${APP}\" to quit" 2>/dev/null || true

echo "[restart] Waiting for Live to exit (up to 15s graceful)..."
for i in $(seq 1 15); do
    if ! pgrep -x "Live" > /dev/null 2>&1; then
        echo "[restart] Live exited gracefully."
        break
    fi
    sleep 1
done

# Force kill if still running
if pgrep -x "Live" > /dev/null 2>&1; then
    echo "[restart] Still running — force killing..."
    pkill -x "Live" 2>/dev/null || true
    sleep 3
fi

if pgrep -x "Live" > /dev/null 2>&1; then
    echo "[restart] ERROR: Live still running after force kill" >&2
    exit 1
fi

sleep 1
echo "[restart] Launching ${APP}..."
open -a "${APP}"

echo "[restart] Polling for bridge on ports 8766 to 8775..."
START=$(date +%s)
while true; do
    NOW=$(date +%s)
    ELAPSED=$((NOW - START))
    if [ $ELAPSED -ge 120 ]; then
        echo "[restart] ERROR: bridge not found within 120s" >&2
        exit 1
    fi
    for PORT in $(seq 8766 8775); do
        if curl -s --max-time 1 "http://127.0.0.1:${PORT}/status" > /dev/null 2>&1; then
            echo "PORT=${PORT}"
            exit 0
        fi
    done
    sleep 2
done
