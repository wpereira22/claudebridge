import os

try:
    from . import bridge_config
except ImportError:
    import bridge_config

CONTEXT_DIR = bridge_config.get_path("data_dir")
PLUGINS_FILE = os.path.join(CONTEXT_DIR, "ableton-plugins.md")

NI_SEARCH_DIRS = [
    os.path.expanduser("~/Documents/Native Instruments"),
    "/Library/Application Support/Native Instruments",
    os.path.expanduser("~/Library/Application Support/Native Instruments"),
]

NI_PRESET_EXTENSIONS = {
    "Massive":   [".nmsv"],
    "Massive X": [".nmsv"],
    "Kontakt":   [".nki"],
    "Battery":   [".nbkt"],
    "FM8":       [".nfm8"],
    "Absynth":   [".nab"],
}


def scan_ni_presets(plugin_name, search_dirs=None, query=None):
    """Scan NI directories for presets. Returns list of {name, path, folder}."""
    if search_dirs is None:
        search_dirs = NI_SEARCH_DIRS

    exts = NI_PRESET_EXTENSIONS.get(plugin_name, [".nmsv", ".nki", ".fxp"])
    query_lower = query.lower() if query else None
    results = []

    for base in search_dirs:
        if not os.path.isdir(base):
            continue
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for fname in files:
                if not any(fname.lower().endswith(ext) for ext in exts):
                    continue
                preset_name = os.path.splitext(fname)[0]
                if query_lower and query_lower not in preset_name.lower():
                    continue
                results.append({
                    "name": preset_name,
                    "path": os.path.join(root, fname),
                    "folder": os.path.basename(root),
                })

    return results


def scan_browser_plugins(browser):
    """Scan Ableton browser plugin categories. Returns list of plugin names."""
    plugins = []
    try:
        for item in browser.plugins.children:
            _collect_plugin_names(item, plugins)
    except Exception:
        pass
    return plugins


def save_plugin_inventory(plugin_names):
    """Write plugin list to <data_dir>/ableton-plugins.md (data_dir from config)."""
    os.makedirs(CONTEXT_DIR, exist_ok=True)
    lines = ["# Installed Ableton Plugins\n\n"]
    for name in sorted(plugin_names):
        lines.append(f"- {name}\n")
    with open(PLUGINS_FILE, "w") as f:
        f.writelines(lines)
    return PLUGINS_FILE


def _collect_plugin_names(item, results, depth=0):
    if depth > 4:
        return
    try:
        if item.is_folder:
            for child in item.children:
                _collect_plugin_names(child, results, depth + 1)
        else:
            if item.name:
                results.append(item.name)
    except Exception:
        pass
