"""The rules in access.py, without a server."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "remote-script", "ClaudeBridge"))
import access

KEY = "k3y-" + "a" * 40


@pytest.mark.parametrize("host", ["127.0.0.1", "127.0.0.2", "localhost", "LocalHost"])
def test_loopback_needs_no_key(host):
    access.check_bind(host, None)


@pytest.mark.parametrize("host", ["0.0.0.0", "", "192.0.2.10", "studio.local", "::", "127.1",
                                  "127.0.0.1.example.com", "localhost.example.com"])
def test_any_other_address_needs_a_key(host):
    with pytest.raises(access.AccessError):
        access.check_bind(host, None)
    access.check_bind(host, KEY)


def write_key(tmp_path, text, mode=0o600):
    path = tmp_path / "key"
    path.write_text(text)
    path.chmod(mode)
    return str(path)


def test_key_from_file(tmp_path):
    assert access.load_key(write_key(tmp_path, KEY + "\n"), environ={}) == KEY


def test_environment_wins_over_file(tmp_path):
    other = "env-" + "b" * 40
    path = write_key(tmp_path, KEY)
    assert access.load_key(path, environ={"CLAUDEBRIDGE_KEY": other}) == other


def test_no_file_means_no_key(tmp_path):
    assert access.load_key(str(tmp_path / "missing"), environ={}) is None


@pytest.mark.parametrize("text", ["", "\n", "tooshort", KEY + " " + KEY, KEY + "\n" + KEY,
                                  KEY + "\u00e9"])
def test_a_bad_key_is_an_error_not_an_open_door(tmp_path, text):
    with pytest.raises(access.AccessError) as e:
        access.load_key(write_key(tmp_path, text), environ={})
    assert not text.strip() or text.strip() not in str(e.value)


@pytest.mark.skipif(os.name != "posix", reason="permission bits")
def test_key_file_others_can_read_is_refused(tmp_path):
    with pytest.raises(access.AccessError, match="chmod 600"):
        access.load_key(write_key(tmp_path, KEY, 0o644), environ={})


def test_right_key_passes():
    assert access.refuse({"Authorization": f"Bearer {KEY}"}, KEY) is None
    assert access.refuse({"Authorization": f"bearer  {KEY} "}, KEY) is None


@pytest.mark.parametrize("value", [None, "", "Bearer", "Bearer ", KEY, f"Basic {KEY}",
                                   f"Bearer {KEY}x", f"Bearer {KEY[:-1]}", "Bearer \u00e9"])
def test_anything_else_is_401(value):
    headers = {} if value is None else {"Authorization": value}
    status, message = access.refuse(headers, KEY)
    assert status == 401
    assert KEY not in message


def test_comparison_is_constant_time(monkeypatch):
    calls = []
    real = access.hmac.compare_digest
    monkeypatch.setattr(access.hmac, "compare_digest", lambda a, b: calls.append(1) or real(a, b))
    access.refuse({"Authorization": f"Bearer {KEY}"}, KEY)
    access.refuse({"Authorization": "Bearer nope"}, KEY)
    assert len(calls) == 2


@pytest.mark.parametrize("key", [None, KEY])
@pytest.mark.parametrize("headers", [{"Origin": "https://example.com"}, {"Origin": "null"},
                                     {"Sec-Fetch-Site": "cross-site"},
                                     {"Sec-Fetch-Site": "same-origin"}])
def test_web_pages_are_refused(headers, key):
    assert access.refuse({**headers, "Authorization": f"Bearer {KEY}"}, key)[0] == 403


def test_address_bar_is_allowed():
    assert access.refuse({"Sec-Fetch-Site": "none", "Host": "localhost:8766"}, None) is None


def test_foreign_host_name_is_refused_without_a_key():
    assert access.refuse({"Host": "example.com:8766"}, None)[0] == 403
    assert access.refuse({"Host": "127.0.0.1:8766"}, None) is None


@pytest.mark.parametrize("name", ["", "  ", None, 5, "../x", "a/b", "a\\b", ".hidden", "a:b",
                                  "a\x00b", "x" * 101])
def test_unsafe_names(name):
    with pytest.raises(ValueError):
        access.safe_name(name)


@pytest.mark.parametrize("name", ["warm vocal", "take 2.1", "Café"])
def test_safe_names(name):
    assert access.safe_name(name) == name
