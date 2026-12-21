import os
import sys
import json
import pytest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'remote-script', 'ClaudeBridge'))
import session_layouts


def _make_mock_track(name, arm=False, can_be_armed=True):
    t = MagicMock()
    t.name = name
    t.arm = arm
    t.can_be_armed = can_be_armed
    t.current_monitoring_state = 0
    t.mixer_device.volume.value = 0.85
    return t


def _make_mock_song(track_names):
    song = MagicMock()
    song.tracks = [_make_mock_track(n) for n in track_names]
    song.tempo = 120.0
    return song


def test_find_track_by_name_exact():
    song = _make_mock_song(["Guitar", "Vocals", "Drums"])
    track = session_layouts._find_track(song, "Guitar")
    assert track is not None
    assert track.name == "Guitar"


def test_find_track_by_name_contains():
    song = _make_mock_song(["3-Audio Guitar", "4-Audio Vocals"])
    track = session_layouts._find_track(song, "Guitar")
    assert track is not None
    assert "Guitar" in track.name


def test_find_track_returns_none_if_missing():
    song = _make_mock_song(["Drums", "Bass"])
    assert session_layouts._find_track(song, "Guitar") is None


def test_apply_layout_arms_matching_track(tmp_path):
    layout = {
        "name": "test",
        "tempo": None,
        "actions": [
            {"type": "arm_track", "name_contains": "Guitar", "monitoring": 1}
        ]
    }
    (tmp_path / "test.json").write_text(json.dumps(layout))
    song = _make_mock_song(["Guitar", "Vocals"])

    with patch("session_layouts.LAYOUTS_DIR", str(tmp_path)):
        result = session_layouts.apply_layout(song, "test")

    assert result["ok"] is True
    assert song.tracks[0].arm is True
    assert song.tracks[0].current_monitoring_state == 1


def test_apply_layout_sets_tempo(tmp_path):
    layout = {"name": "test", "tempo": 80, "actions": []}
    (tmp_path / "test.json").write_text(json.dumps(layout))
    song = _make_mock_song([])

    with patch("session_layouts.LAYOUTS_DIR", str(tmp_path)):
        session_layouts.apply_layout(song, "test")

    assert song.tempo == 80


def test_apply_layout_missing_returns_error(tmp_path):
    with patch("session_layouts.LAYOUTS_DIR", str(tmp_path)):
        result = session_layouts.apply_layout(MagicMock(), "nonexistent")
    assert "error" in result
