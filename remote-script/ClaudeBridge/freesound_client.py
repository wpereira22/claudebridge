import os
import json
import urllib.request
import urllib.parse

try:
    from . import bridge_config
    from .access import safe_name
except ImportError:
    import bridge_config
    from access import safe_name

FREESOUND_API_BASE = "https://freesound.org/apiv2"
DOWNLOAD_DIR = bridge_config.get_path("freesound_download_dir")
KEY_PATH = bridge_config.get_path("freesound_key_file")
KEYCHAIN_SERVICE = bridge_config.get("freesound_keychain_service")
KEYCHAIN_ACCOUNT = bridge_config.get("freesound_keychain_account")


def search(query, duration_min=None, duration_max=None, tag=None, api_key=None):
    """Search Freesound. Returns list of {id, name, duration, preview_url, license}."""
    if api_key is None:
        api_key = _load_key()

    params = {
        "query": query,
        "token": api_key,
        "fields": "id,name,duration,previews,license,tags",
        "page_size": 15,
        "sort": "rating_desc",
    }
    f = _build_filter(duration_min, duration_max, tag)
    if f:
        params["filter"] = f

    url = f"{FREESOUND_API_BASE}/search/text/?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=10) as r:
        data = json.loads(r.read())

    results = []
    for s in data.get("results", []):
        previews = s.get("previews", {})
        results.append({
            "id": s["id"],
            "name": s["name"],
            "duration": round(s["duration"], 1),
            "preview_url": previews,
            "license": s.get("license", ""),
        })
    return results


def download(sound_id, filename, api_key=None):
    """Download HQ preview OGG for a sound. Returns local file path."""
    safe_name(filename)
    if api_key is None:
        api_key = _load_key()

    url = f"{FREESOUND_API_BASE}/sounds/{sound_id}/?token={api_key}&fields=previews,name"
    with urllib.request.urlopen(url, timeout=10) as r:
        data = json.loads(r.read())

    previews = data.get("previews", {})
    preview_url = previews.get("preview-hq-ogg") or previews.get("preview-lq-ogg")
    if not preview_url:
        raise ValueError(f"No preview URL available for sound {sound_id}")

    os.makedirs(DOWNLOAD_DIR, exist_ok=True)

    if not filename.endswith(".ogg"):
        filename += ".ogg"

    dest = os.path.join(DOWNLOAD_DIR, filename)
    urllib.request.urlretrieve(preview_url, dest)
    return dest


def _load_key():
    # Key lives in the macOS login keychain (generic password, service name from
    # config); the plain file at KEY_PATH is the fallback.
    try:
        import subprocess
        cmd = ["/usr/bin/security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"]
        if KEYCHAIN_ACCOUNT:
            cmd[2:2] = ["-a", KEYCHAIN_ACCOUNT]
        key = subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
        if key:
            return key
    except Exception:
        pass
    if not os.path.exists(KEY_PATH):
        raise FileNotFoundError(
            f"Freesound API key not found in the keychain (service {KEYCHAIN_SERVICE}) "
            f"or at {KEY_PATH}. Get one at https://freesound.org/apiv2/apply and store it "
            "in either place."
        )
    with open(KEY_PATH) as f:
        return f.read().strip()


def _build_filter(duration_min, duration_max, tag):
    parts = []
    if duration_min is not None:
        parts.append(f"duration:[{duration_min} TO *]")
    if duration_max is not None:
        parts.append(f"duration:[* TO {duration_max}]")
    if tag:
        parts.append(f"tag:{tag}")
    return " ".join(parts)
