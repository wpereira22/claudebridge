#!/usr/bin/env bash
set -e
PASS=0; FAIL=0

check() {
  local desc="$1" expected="$2" actual="$3"
  if echo "$actual" | grep -q "$expected"; then
    echo "PASS: $desc"; PASS=$((PASS + 1))
  else
    echo "FAIL: $desc — expected '$expected' got '$actual'"; FAIL=$((FAIL + 1))
  fi
}

# Port discovery
PORT=$(cat /tmp/ableton_port 2>/dev/null || echo "none")
check "port file exists" "[0-9]" "$PORT"

# Get tempo
TEMPO=$(cb get tempo)
check "get tempo returns number" "^[0-9]" "$TEMPO"

# Set tempo and read back
sleep 0.5
cb set tempo 93 > /dev/null
sleep 0.5
TEMPO2=$(cb get tempo)
check "set tempo to 93" "93" "$TEMPO2"

# Schema
sleep 0.5
SCHEMA=$(cb schema song)
check "schema has properties" "properties" "$SCHEMA"

# Snapshot
sleep 2
SNAP=$(cb snapshot)
check "snapshot returns tracks" "tracks" "$SNAP"

echo ""
echo "Results: $PASS passed, $FAIL failed"
[ $FAIL -eq 0 ]
