"""The built cb command against the real server. Skipped until cli is built."""
import os
import shutil
import subprocess

import fake_live
import pytest

CB = os.path.join(os.path.dirname(__file__), "..", "cli", "dist", "index.js")
KEY = "cli-key-" + "q" * 40

pytestmark = pytest.mark.skipif(not (shutil.which("node") and os.path.exists(CB)),
                                reason="needs node, and npm run build in cli/")


@pytest.fixture
def key_file(tmp_path):
    path = tmp_path / "key"
    path.write_text(KEY + "\n")
    path.chmod(0o600)
    return str(path)


def cb(*args, **env):
    base = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDEBRIDGE_")}
    base["HOME"] = "/nonexistent"
    base["CLAUDEBRIDGE_FIRST_PORT"] = str(fake_live.FIRST_PORT)
    return subprocess.run(["node", CB, *args], env={**base, **env},
                          capture_output=True, text=True, timeout=30)


def test_no_key(monkeypatch):
    b = fake_live.RunningBridge()
    try:
        assert cb("get", "tempo").stdout.strip() == "120"
        assert '"ok": true' in cb("set", "tempo", "93").stdout
        assert b.song.tempo == 93
        assert '"bpm": 93' in cb("call", "/status").stdout
        failed = cb("call", "nope")
        assert failed.returncode == 1 and "Unknown route" in failed.stdout
    finally:
        b.close()


def test_key(key_file):
    b = fake_live.RunningBridge(bind_host="0.0.0.0", key_file=key_file)
    try:
        missing = cb("get", "tempo")
        assert missing.returncode == 1 and "needs a key" in missing.stderr
        wrong = cb("get", "tempo", CLAUDEBRIDGE_KEY="wrong" * 8)
        assert wrong.returncode == 1 and "did not accept the key" in wrong.stderr
        assert "wrong" * 8 not in wrong.stderr
        assert cb("get", "tempo", CLAUDEBRIDGE_KEY=KEY).stdout.strip() == "120"
        assert cb("get", "tempo", CLAUDEBRIDGE_KEY_FILE=key_file).stdout.strip() == "120"
    finally:
        b.close()


def test_not_running():
    result = cb("get", "tempo")
    assert result.returncode == 1 and "not found on 127.0.0.1" in result.stderr
