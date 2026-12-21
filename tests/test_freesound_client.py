import pytest
import json
import os
import sys
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'remote-script', 'ClaudeBridge'))
import freesound_client

MOCK_SEARCH_RESPONSE = {
    "results": [
        {
            "id": 456789,
            "name": "indie-kick-loop.wav",
            "duration": 4.2,
            "previews": {
                "preview-hq-ogg": "https://freesound.org/data/previews/456/456789_hq.ogg",
                "preview-lq-ogg": "https://freesound.org/data/previews/456/456789_lq.ogg",
            },
            "license": "http://creativecommons.org/licenses/by/4.0/",
            "tags": ["drums", "kick", "indie", "loop"],
        }
    ]
}

MOCK_SOUND_RESPONSE = {
    "previews": {
        "preview-hq-ogg": "https://freesound.org/data/previews/456/456789_hq.ogg"
    },
    "name": "indie-kick-loop.wav",
}

def _make_mock_urlopen(response_data):
    mock_resp = MagicMock()
    mock_resp.read.return_value = json.dumps(response_data).encode()
    mock_resp.__enter__ = lambda s: s
    mock_resp.__exit__ = MagicMock(return_value=False)
    return mock_resp


def test_search_returns_formatted_results():
    with patch("urllib.request.urlopen", return_value=_make_mock_urlopen(MOCK_SEARCH_RESPONSE)):
        results = freesound_client.search("indie kick", api_key="test-key")
    assert len(results) == 1
    r = results[0]
    assert r["id"] == 456789
    assert r["name"] == "indie-kick-loop.wav"
    assert r["duration"] == 4.2
    assert "preview-hq-ogg" in r["preview_url"]
    assert "license" in r


def test_search_duration_filter_included_in_url():
    captured_url = []

    def fake_urlopen(url, timeout=10):
        captured_url.append(url)
        return _make_mock_urlopen({"results": []})

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        freesound_client.search("drums", duration_min=2, duration_max=8, api_key="k")

    assert len(captured_url) == 1
    assert "duration" in captured_url[0]


def test_search_tag_filter_included_in_url():
    captured_url = []

    def fake_urlopen(url, timeout=10):
        captured_url.append(url)
        return _make_mock_urlopen({"results": []})

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        freesound_client.search("drums", tag="loop", api_key="k")

    assert "tag%3Aloop" in captured_url[0] or "tag:loop" in captured_url[0]


def test_build_filter_duration_only():
    f = freesound_client._build_filter(2, 8, None)
    assert "duration:[2 TO *]" in f
    assert "duration:[* TO 8]" in f


def test_build_filter_empty():
    assert freesound_client._build_filter(None, None, None) == ""


def test_build_filter_tag_only():
    f = freesound_client._build_filter(None, None, "loop")
    assert f == "tag:loop"


def test_download_saves_file(tmp_path):
    with patch("urllib.request.urlopen", return_value=_make_mock_urlopen(MOCK_SOUND_RESPONSE)), \
         patch("urllib.request.urlretrieve") as mock_retrieve, \
         patch("freesound_client.DOWNLOAD_DIR", str(tmp_path)):
        path = freesound_client.download(456789, "my-kick", api_key="test-key")

    assert path.endswith("my-kick.ogg")
    mock_retrieve.assert_called_once()
    call_args = mock_retrieve.call_args[0]
    assert "456789_hq.ogg" in call_args[0]
    assert "my-kick.ogg" in call_args[1]


def test_download_appends_extension_if_missing(tmp_path):
    with patch("urllib.request.urlopen", return_value=_make_mock_urlopen(MOCK_SOUND_RESPONSE)), \
         patch("urllib.request.urlretrieve"), \
         patch("freesound_client.DOWNLOAD_DIR", str(tmp_path)):
        path = freesound_client.download(456789, "no-ext", api_key="test-key")
    assert path.endswith(".ogg")


def test_load_key_raises_if_missing(tmp_path):
    with patch("subprocess.run", side_effect=OSError("no keychain in tests")), \
         patch("freesound_client.KEY_PATH", str(tmp_path / "missing.key")):
        with pytest.raises(FileNotFoundError):
            freesound_client._load_key()
