"""Optional local configuration for ClaudeBridge.

Settings come from a JSON file: `config.json` next to this module, or the path
in the CLAUDEBRIDGE_CONFIG environment variable. Every key is optional; a
missing file or key falls back to DEFAULTS below. See config.example.json.

A file is used rather than environment variables alone because Ableton Live is
a GUI application and does not inherit variables from your shell profile.
"""
import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.environ.get("CLAUDEBRIDGE_CONFIG", os.path.join(_HERE, "config.json"))

DEFAULTS = {
    # Address the HTTP server binds to. "127.0.0.1" accepts connections from
    # this machine only. Any other address needs a shared key: see access.py.
    "bind_host": "127.0.0.1",
    # File holding the shared key. The CLAUDEBRIDGE_KEY variable wins over it.
    "key_file": "~/.claudebridge/key",
    # Folders walked once at startup to index audio file names for /browse_samples.
    "sample_dirs": [
        "~/Music/Ableton/User Library/Samples",
        "~/Music/Ableton/Factory Packs",
        "~/Music",
        "~/Documents",
        "~/Desktop",
    ],
    # Where /installed_plugins writes its plugin inventory (ableton-plugins.md).
    "data_dir": "~/.claudebridge",
    # Where /download_freesound saves preview files.
    "freesound_download_dir": "~/Music/Samples/Claude Downloads",
    # Freesound API key lookup: macOS keychain item first, then this file.
    "freesound_keychain_service": "claudebridge.freesound_key",
    "freesound_keychain_account": "",
    "freesound_key_file": "~/.freesound_key",
}


def read_file():
    """Return (settings, problem). A missing file is not a problem."""
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}, None
    except Exception as e:
        return {}, f"{CONFIG_PATH} was ignored: {e}"
    if not isinstance(data, dict):
        return {}, f"{CONFIG_PATH} was ignored: it must hold a JSON object"
    return {k: v for k, v in data.items() if k in DEFAULTS}, None


def load():
    """Return DEFAULTS overlaid with whatever the config file provides."""
    return {**DEFAULTS, **read_file()[0]}


def get(key):
    return load()[key]


def get_path(key):
    return os.path.expanduser(get(key))
