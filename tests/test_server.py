"""The real script over real HTTP, with a fake Live behind it."""
import json
import os
import socket
import time
import urllib.error
import urllib.request

import fake_live
import pytest

KEY = "test-key-" + "z" * 40


@pytest.fixture
def start(monkeypatch):
    monkeypatch.delenv("CLAUDEBRIDGE_KEY", raising=False)
    running = []

    def _start(**kw):
        running.append(fake_live.RunningBridge(**kw))
        return running[-1]

    yield _start
    for bridge in running:
        if not bridge.closed:
            bridge.close()


@pytest.fixture
def key_file(tmp_path):
    path = tmp_path / "key"
    path.write_text(KEY + "\n")
    path.chmod(0o600)
    return str(path)


def call(bridge, path, body=None, raw=None, headers=None):
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    req = urllib.request.Request(f"http://127.0.0.1:{bridge.port}{path}", data, headers or {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def auth(key=KEY):
    return {"Authorization": f"Bearer {key}"}


# ── Access ──────────────────────────────────────────────────────────────────

def test_localhost_works_with_no_setup(start):
    b = start()
    assert call(b, "/status")[1]["track_count"] == 2
    assert call(b, "/set_tempo", {"bpm": 96}) == (200, {"bpm": 96.0})


def test_open_address_without_key_does_not_start(start):
    b = start(bind_host="0.0.0.0")
    assert b.port is None and b.script._server is None
    assert "NOT STARTED" in b.log and "no key" in b.log
    assert b.script.shown


def test_open_address_with_key(start, key_file):
    b = start(bind_host="0.0.0.0", key_file=key_file)
    assert call(b, "/status")[0] == 401
    assert call(b, "/status", headers=auth("wrong" * 10))[0] == 401
    assert call(b, "/status", headers=auth())[0] == 200


def test_key_also_applies_on_localhost(start, key_file):
    b = start(key_file=key_file)
    assert call(b, "/status")[0] == 401
    assert call(b, "/status", headers=auth())[0] == 200


def test_refused_requests_change_nothing(start, key_file):
    b = start(key_file=key_file)
    assert call(b, "/set_tempo", {"bpm": 60})[0] == 401
    assert call(b, "/set_tempo", {"bpm": 60}, headers={**auth(), "Origin": "https://x.example"})[0] == 403
    time.sleep(0.1)
    assert b.song.tempo == 120.0


def test_key_is_never_logged_or_returned(start, key_file):
    b = start(bind_host="0.0.0.0", key_file=key_file)
    replies = [call(b, "/status"), call(b, "/status", headers=auth()),
               call(b, "/nope", headers=auth()), call(b, "/set_track", {}, headers=auth())]
    assert KEY not in b.log and KEY not in json.dumps(replies)


def test_bad_key_file_stops_the_bridge_even_on_localhost(start, tmp_path):
    path = tmp_path / "key"
    path.write_text("short")
    path.chmod(0o600)
    b = start(key_file=str(path))
    assert b.port is None and "NOT STARTED" in b.log


def test_address_this_machine_does_not_have(start, key_file):
    b = start(bind_host="192.0.2.1", key_file=key_file)
    assert b.port is None and "could not listen on 192.0.2.1" in b.log


# ── Plumbing ────────────────────────────────────────────────────────────────

def test_second_copy_takes_the_next_port(start):
    first, second = start(), start()
    assert second.port > first.port
    assert call(second, "/status")[0] == 200


def test_restart_keeps_the_same_port(start):
    # A port that was just closed is not "taken". Moving on to the next one
    # would break every client that remembers the address.
    first = start()
    port = first.port
    call(first, "/status")
    first.close()
    assert start().port == port


def test_silent_connection_does_not_block_others(start):
    b = start()
    with socket.create_connection(("127.0.0.1", b.port)):
        began = time.time()
        assert call(b, "/status")[0] == 200
        assert time.time() - began < 2


def test_bad_bodies_get_an_answer(start):
    b = start()
    assert call(b, "/set_tempo", raw=b"{oops")[0] == 400
    assert call(b, "/set_tempo", raw=b"[1]")[0] == 400
    assert "bpm" in call(b, "/set_tempo", {})[1]["error"]
    assert "Unknown route" in call(b, "/nope")[1]["error"]


def test_timed_out_request_does_not_run_later(start, monkeypatch):
    b = start(live_responds=False)
    monkeypatch.setattr(fake_live.module, "REPLY_TIMEOUT", 0.2)
    assert call(b, "/set_tempo", {"bpm": 60})[1]["error"] == "timeout"
    b.live_responds = True
    time.sleep(0.2)
    assert b.song.tempo == 120.0


def test_freesound_does_not_wait_for_live(start, monkeypatch):
    b = start(live_responds=False)
    monkeypatch.setattr(fake_live.module.freesound_client, "search", lambda q, **kw: [{"id": 1}])
    assert call(b, "/search_freesound?q=kick")[1]["count"] == 1


# ── Routes that were broken ─────────────────────────────────────────────────

def test_macros(start):
    b = start()
    macros = call(b, "/get_macros?track=0&device=1")[1]["macros"]
    assert [m["name"] for m in macros] == ["Warmth", "Macro 2"]
    assert call(b, "/set_macro", {"track": 0, "device": 1, "macro": 0, "value": 0.7})[1]["ok"]
    assert b.song.tracks[0].devices[1].parameters[1].value == 0.7
    assert "error" in call(b, "/get_macros?track=0&device=0")[1]


def test_move_device(start):
    b = start()
    assert call(b, "/move_device", {"track": 0, "from": 1, "to": 0})[1]["ok"]
    assert [d.name for d in b.song.tracks[0].devices] == ["My Rack", "Reverb"]


def test_load_chain_loads_everything_in_order(start):
    b = start()
    fake_live.browser.loaded.clear()
    call(b, "/load_chain", {"track": 0, "devices": ["Reverb", "No Such Thing", "EQ Eight"]})
    time.sleep(1.6)
    assert fake_live.browser.loaded == ["Reverb", "EQ Eight"]
    assert "'No Such Thing' not found" in b.log


def test_midi_map_without_channel(start, monkeypatch):
    b = start()
    monkeypatch.setattr(b.script, "_save_mappings", lambda: None)
    b.script._midi_mappings = []
    for _ in range(2):
        reply = call(b, "/midi_map", {"cc": 20, "action": "looper_cycle", "track": 0, "device": 0})[1]
        assert reply["mapping"]["channel"] == 1
    assert len(b.script._midi_mappings) == 1
    fake_live.Live.MidiMap.forwarded.clear()
    b.script.build_midi_map(99)
    assert fake_live.Live.MidiMap.forwarded == [(7, 99, 0, 20)]


def test_names_cannot_leave_their_folder(start):
    b = start()
    for route in ("/save_tone", "/load_tone", "/delete_tone", "/save_layout", "/apply_layout"):
        assert "plain file name" in call(b, route, {"name": "../layouts/loop"})[1]["error"], route
    reply = call(b, "/download_freesound", {"sound_id": 1, "filename": "../../x"})[1]
    assert "plain file name" in reply["error"]
    assert os.path.exists(os.path.join(os.path.dirname(__file__), "..", "remote-script",
                                       "ClaudeBridge", "layouts", "loop.json"))


def test_lom_stays_inside_live(start):
    b = start()
    assert call(b, "/lom?path=tracks[0].name")[1] == {"value": "Vocals"}
    assert "not a Live property" in call(b, "/lom?path=__class__")[1]["error"]
    names = [p["name"] for p in call(b, "/lom/schema?path=tracks[0]")[1]["properties"]]
    assert "mute" in names
