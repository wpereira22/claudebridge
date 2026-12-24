import os
import json

try:
    from .access import safe_name
except ImportError:
    from access import safe_name

LAYOUTS_DIR = os.path.join(os.path.dirname(__file__), "layouts")


def list_layouts():
    """Return names of available layout presets."""
    if not os.path.isdir(LAYOUTS_DIR):
        return []
    return [f[:-5] for f in os.listdir(LAYOUTS_DIR) if f.endswith(".json")]


def apply_layout(song, name):
    """Apply a named layout to the current session. Returns {ok, applied} or {error}."""
    layout = _load_layout(name)
    if layout is None:
        available = list_layouts()
        return {"error": f"Layout '{name}' not found. Available: {available}"}

    applied = []

    if layout.get("tempo"):
        try:
            song.tempo = float(layout["tempo"])
            applied.append(f"tempo={layout['tempo']}")
        except Exception as e:
            applied.append(f"tempo error: {e}")

    for action in layout.get("actions", []):
        action_type = action.get("type")
        try:
            if action_type == "arm_track":
                track = _find_track(song, action["name_contains"])
                if track and getattr(track, "can_be_armed", True):
                    track.arm = True
                    track.current_monitoring_state = int(action.get("monitoring", 1))
                    applied.append(f"armed {track.name}")
            elif action_type == "disarm_track":
                track = _find_track(song, action["name_contains"])
                if track:
                    track.arm = False
                    applied.append(f"disarmed {track.name}")
            elif action_type == "select_track":
                track = _find_track(song, action["name_contains"])
                if track:
                    song.view.selected_track = track
                    applied.append(f"selected {track.name}")
            elif action_type == "mute_track":
                track = _find_track(song, action["name_contains"])
                if track:
                    track.mute = bool(action.get("mute", True))
                    applied.append(f"{'muted' if track.mute else 'unmuted'} {track.name}")
            elif action_type == "set_volume":
                track = _find_track(song, action["name_contains"])
                if track:
                    track.mixer_device.volume.value = float(action["value"])
                    applied.append(f"volume {track.name}={action['value']}")
        except Exception as e:
            applied.append(f"{action_type} error: {e}")

    return {"ok": True, "layout": name, "applied": applied}


def save_layout(song, name):
    """Snapshot current session state as a named layout JSON."""
    safe_name(name)
    os.makedirs(LAYOUTS_DIR, exist_ok=True)
    actions = []
    for track in song.tracks:
        if track.arm:
            actions.append({
                "type": "arm_track",
                "name_contains": track.name,
                "monitoring": int(track.current_monitoring_state),
            })
    layout = {
        "name": name,
        "tempo": song.tempo,
        "actions": actions,
    }
    path = os.path.join(LAYOUTS_DIR, f"{name}.json")
    with open(path, "w") as f:
        json.dump(layout, f, indent=2)
    return path


def _load_layout(name):
    safe_name(name)
    path = os.path.join(LAYOUTS_DIR, f"{name}.json")
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return json.load(f)


def _find_track(song, name_contains):
    name_lower = name_contains.lower()
    for t in song.tracks:
        if t.name.lower() == name_lower:
            return t
    for t in song.tracks:
        if name_lower in t.name.lower():
            return t
    return None
