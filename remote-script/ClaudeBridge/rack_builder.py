import os
import re

TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")

TEMPLATE_MAP = {
    "vocal": "vocal-chain.adg",
    "vocal-chain": "vocal-chain.adg",
    "vocals": "vocal-chain.adg",
    "guitar": "guitar-chain.adg",
    "guitar-chain": "guitar-chain.adg",
    "drums": "drums-basic.adg",
    "drums-basic": "drums-basic.adg",
    "drum": "drums-basic.adg",
}


def list_templates():
    """Return names of available rack templates."""
    seen_files = set()
    templates = []
    for key, fname in TEMPLATE_MAP.items():
        path = os.path.join(TEMPLATES_DIR, fname)
        if os.path.exists(path) and fname not in seen_files:
            seen_files.add(fname)
            templates.append({"name": key, "file": fname, "path": path})
    return templates


def resolve_template_path(name):
    """Return absolute path to a template .adg file, or None if not found."""
    key = name.lower().strip()
    fname = TEMPLATE_MAP.get(key)
    if not fname:
        return None
    path = os.path.join(TEMPLATES_DIR, fname)
    return path if os.path.exists(path) else None


def load_rack_template(song, browser, track_index, template_name):
    """
    Load a rack template .adg onto the specified track.
    Selects the track first (required by browser.load_item).
    Returns dict with ok/error.
    """
    path = resolve_template_path(template_name)
    if path is None:
        available = list(TEMPLATE_MAP.keys())
        return {"error": f"Template '{template_name}' not found. Available: {available}"}

    track = song.tracks[track_index]
    song.view.selected_track = track

    fname = os.path.basename(path)
    item = _find_adg_in_browser(browser, fname)
    if item is None:
        return {
            "error": f"Could not find '{fname}' in Ableton browser. "
                     f"Make sure it exists in your User Library/Racks/ folder.",
            "template_path": path,
        }

    browser.load_item(item)
    return {"ok": True, "template": template_name, "track": track.name, "file": fname}


def _macro_params(device):
    """Return a rack's macro parameters, in order.

    Live has no "macros" list. The macros are ordinary parameters whose
    original_name stays "Macro 1", "Macro 2" and so on after they are renamed.
    """
    if not getattr(device, "can_have_chains", False):
        return []
    return [p for p in device.parameters
            if re.fullmatch(r"Macro \d+", str(getattr(p, "original_name", p.name)))]


def get_macro_info(song, track_index, device_index):
    """Return current macro names and values for a rack device."""
    track = song.tracks[track_index]
    device = track.devices[device_index]

    params = _macro_params(device)
    if not params:
        return {"error": "Device is not a rack, or it has no macros"}

    macros = []
    for i, m in enumerate(params):
        macros.append({
            "index": i,
            "name": m.name,
            "value": round(m.value, 4),
            "min": m.min,
            "max": m.max,
        })
    return {"macros": macros, "track": track.name, "device": device.name}


def set_macro_value(song, track_index, device_index, macro_index, value):
    """Set a macro value on a rack device."""
    track = song.tracks[track_index]
    device = track.devices[device_index]

    macros = _macro_params(device)
    if not macros:
        return {"error": "Device is not a rack, or it has no macros"}
    if macro_index < 0 or macro_index >= len(macros):
        return {"error": f"Macro index {macro_index} out of range (0-{len(macros)-1})"}

    macros[macro_index].value = float(value)
    return {
        "ok": True,
        "macro": macro_index,
        "name": macros[macro_index].name,
        "value": macros[macro_index].value,
    }


def _find_adg_in_browser(browser, filename):
    """Search Ableton browser user_library for a file matching filename."""
    name_lower = filename.lower()
    try:
        return _search_browser_items(browser.user_library.children, name_lower)
    except Exception:
        return None


def _search_browser_items(items, name_lower, depth=0):
    if depth > 6:
        return None
    for item in items:
        try:
            if not item.is_folder and item.name.lower() == name_lower:
                return item
            if item.is_folder:
                result = _search_browser_items(item.children, name_lower, depth + 1)
                if result:
                    return result
        except Exception:
            pass
    return None
