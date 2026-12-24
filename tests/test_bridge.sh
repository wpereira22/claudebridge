#!/usr/bin/env bash
# Integration test against a running bridge. Usage: tests/test_bridge.sh [PORT]
# WARNING: this changes the open Live set (creates scenes, clamps mix values,
# saves and deletes a tone called "test_tone"). Run it on a scratch set.
# With no PORT it calls scripts/restart_ableton.sh, which quits Live first.

PASS=0
FAIL=0
PORT="${1:-}"

pass() { echo "  PASS: $1"; PASS=$((PASS+1)); }
fail() { echo "  FAIL: $1"; FAIL=$((FAIL+1)); }

if [ -z "$PORT" ]; then
    echo "==> No PORT provided, restarting Ableton for clean state..."
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    OUTPUT=$("$SCRIPT_DIR/../scripts/restart_ableton.sh")
    echo "$OUTPUT"
    PORT=$(echo "$OUTPUT" | grep "^PORT=" | cut -d= -f2)
    if [ -z "$PORT" ]; then
        echo "ERROR: could not determine port from restart_ableton.sh" >&2
        exit 1
    fi
fi

BASE="http://127.0.0.1:${PORT}"

# Send the shared key if there is one, as cb does.
KEY="${CLAUDEBRIDGE_KEY:-$(cat "$HOME/.claudebridge/key" 2>/dev/null || true)}"
if [ -n "$KEY" ]; then
    curl() { command curl -H "Authorization: Bearer $KEY" "$@"; }
fi

echo "==> Testing ClaudeBridge at $BASE"

# ── Tone Memory ─────────────────────────────────────────────────────────────
echo ""
echo "--- Tone Memory ---"

RES=$(curl -s -X POST "$BASE/save_tone" -H "Content-Type: application/json" -d '{"name":"test_tone"}')
if echo "$RES" | grep -q '"ok".*true'; then
    pass "save_tone"
else
    fail "save_tone: $RES"
fi

RES=$(curl -s "$BASE/list_tones")
if echo "$RES" | grep -q 'test_tone'; then
    pass "list_tones contains saved tone"
else
    fail "list_tones does not contain test_tone: $RES"
fi

RES=$(curl -s -X POST "$BASE/load_tone" -H "Content-Type: application/json" -d '{"name":"test_tone"}')
if echo "$RES" | grep -q '"ok".*true'; then
    pass "load_tone"
else
    fail "load_tone: $RES"
fi

RES=$(curl -s -X POST "$BASE/delete_tone" -H "Content-Type: application/json" -d '{"name":"test_tone"}')
if echo "$RES" | grep -q '"ok".*true'; then
    pass "delete_tone"
else
    fail "delete_tone: $RES"
fi

RES=$(curl -s "$BASE/list_tones")
if ! echo "$RES" | grep -q 'test_tone'; then
    pass "list_tones no longer contains deleted tone"
else
    fail "list_tones still contains test_tone after delete: $RES"
fi

# ── Sample Scout ─────────────────────────────────────────────────────────────
echo ""
echo "--- Sample Scout ---"

RES=$(curl -s "$BASE/browse_samples?q=kick")
if echo "$RES" | grep -q '"count"'; then
    pass "browse_samples returns count field"
else
    fail "browse_samples missing count: $RES"
fi

RES=$(curl -s "$BASE/browse_samples?q=ZZZNONEXISTENT_XYZ_99999")
COUNT=$(echo "$RES" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('count','-1'))" 2>/dev/null || echo "-1")
if [ "$COUNT" = "0" ]; then
    pass "non-matching query returns count=0"
else
    fail "non-matching query expected count=0, got: $COUNT ($RES)"
fi

# ── Mix Engineer ─────────────────────────────────────────────────────────────
echo ""
echo "--- Mix Engineer ---"

for STYLE in studio live_performance intimate; do
    RES=$(curl -s -X POST "$BASE/auto_mix" -H "Content-Type: application/json" -d "{\"style\":\"$STYLE\"}")
    if echo "$RES" | grep -q '"ok".*true'; then
        pass "auto_mix style=$STYLE"
    else
        fail "auto_mix style=$STYLE: $RES"
    fi
done

# ── Arrange Scenes ────────────────────────────────────────────────────────────
echo ""
echo "--- Arrange Scenes ---"

STRUCTURE='["verse","chorus","verse","bridge","chorus"]'
RES=$(curl -s -X POST "$BASE/arrange_scenes" \
    -H "Content-Type: application/json" \
    -d "{\"structure\":$STRUCTURE,\"track_roles\":{\"0\":\"guitar\",\"1\":\"vocal\"},\"source_scene\":0}")
CREATED=$(echo "$RES" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('scenes_created','-1'))" 2>/dev/null || echo "-1")
if [ "$CREATED" = "5" ]; then
    pass "arrange_scenes creates correct number of scenes (5)"
else
    fail "arrange_scenes expected scenes_created=5, got: $CREATED ($RES)"
fi

# ── Conductor ─────────────────────────────────────────────────────────────────
echo ""
echo "--- Live Session Conductor ---"

PLAN='[{"at":999,"action":"set_device_param","track":0,"device":0,"param":"Device On","value":1}]'
RES=$(curl -s -X POST "$BASE/start_conductor" -H "Content-Type: application/json" -d "{\"plan\":$PLAN}")
if echo "$RES" | grep -q '"ok".*true'; then
    pass "start_conductor"
else
    fail "start_conductor: $RES"
fi

sleep 1
RES=$(curl -s "$BASE/conductor_status")
RUNNING=$(echo "$RES" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('running',False))" 2>/dev/null || echo "False")
if [ "$RUNNING" = "True" ]; then
    pass "conductor_status.running=true after start"
else
    fail "conductor_status.running expected True, got: $RUNNING ($RES)"
fi

RES=$(curl -s -X POST "$BASE/start_conductor" -H "Content-Type: application/json" -d "{\"plan\":$PLAN}")
if echo "$RES" | grep -q '"error"'; then
    pass "double-start returns error"
else
    fail "double-start should return error: $RES"
fi

RES=$(curl -s -X POST "$BASE/stop_conductor")
if echo "$RES" | grep -q '"ok".*true'; then
    pass "stop_conductor"
else
    fail "stop_conductor: $RES"
fi

sleep 1
RES=$(curl -s "$BASE/conductor_status")
RUNNING=$(echo "$RES" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('running',False))" 2>/dev/null || echo "False")
if [ "$RUNNING" = "False" ]; then
    pass "conductor_status.running=false after stop"
else
    fail "conductor_status.running expected False, got: $RUNNING ($RES)"
fi

# ── Summary ──────────────────────────────────────────────────────────────────
echo ""
echo "=============================="
echo "  $PASS passed, $FAIL failed"
echo "=============================="
exit $FAIL
