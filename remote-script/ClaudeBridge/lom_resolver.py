import re

_INDEX_RE = re.compile(r'^(\w+)\[(\d+)\]$')

def _parse_segment(seg):
    """Return (attr, index) where index is int or None."""
    # Live's own properties never start with an underscore; Python internals do.
    if seg.startswith("_"):
        raise ValueError(f"not a Live property: {seg}")
    m = _INDEX_RE.match(seg)
    if m:
        return m.group(1), int(m.group(2))
    return seg, None

def resolve(root, path):
    """Walk LOM object graph from root using dot/bracket path. Returns value."""
    obj = root
    for seg in path.split("."):
        attr, idx = _parse_segment(seg)
        obj = getattr(obj, attr)
        if idx is not None:
            obj = obj[idx]
    return obj

def set_value(root, path, value):
    """Set terminal property at path. Walks to parent, then setattr."""
    parts = path.split(".")
    parent_path = ".".join(parts[:-1])
    terminal = parts[-1]
    attr, idx = _parse_segment(terminal)

    if parent_path:
        parent = resolve(root, parent_path)
    else:
        parent = root

    if idx is not None:
        collection = getattr(parent, attr)
        collection[idx] = value
    else:
        setattr(parent, attr, value)

def serialize(obj):
    """Convert LOM object to JSON-safe value. Shallow — does not recurse into LOM objects."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, (list, tuple)):
        return [serialize(item) for item in obj]
    if isinstance(obj, dict):
        return {k: serialize(v) for k, v in obj.items()}
    # Live collection-like objects — return shallow list of type+name only
    try:
        length = len(obj)
        results = []
        for i in range(length):
            item = obj[i]
            entry = {"_type": type(item).__name__, "_index": i}
            # Grab name if it's a safe scalar
            try:
                n = item.name
                if isinstance(n, str):
                    entry["name"] = n
            except Exception:
                pass
            results.append(entry)
        return results
    except (TypeError, AttributeError, KeyError):
        pass
    # Single LOM object — return type stub, not full recursion
    result = {"_type": type(obj).__name__}
    try:
        n = obj.name
        if isinstance(n, str):
            result["name"] = n
    except Exception:
        pass
    return result

# Safe scalar property names that can be read without crashing Live
_SAFE_SONG_PROPS = [
    "tempo", "signature_numerator", "signature_denominator", "is_playing",
    "current_song_time", "loop", "loop_start", "loop_length", "overdub",
    "metronome", "record_mode", "session_record", "groove_amount",
    "swing_amount", "name", "root_note", "scale_name", "scale_mode",
    "clip_trigger_quantization", "midi_recording_quantization",
    "exclusive_arm", "exclusive_solo",
]

_SAFE_TRACK_PROPS = [
    "name", "mute", "solo", "arm", "current_monitoring_state",
    "can_be_armed", "is_foldable", "is_grouped", "is_visible",
    "output_meter_level", "output_meter_left", "output_meter_right",
]

_SAFE_DEVICE_PROPS = ["name", "is_active", "type", "class_name"]
_SAFE_CLIP_PROPS = ["name", "is_playing", "is_recording", "length", "looping", "pitch_coarse", "pitch_fine"]

def schema(obj):
    """Return {type, properties} using only safe known property sets to avoid Live crashes."""
    type_name = type(obj).__name__

    if type_name == "Song":
        safe = _SAFE_SONG_PROPS
    elif type_name in ("Track", "AudioTrack", "MidiTrack", "GroupTrack", "ReturnTrack"):
        safe = _SAFE_TRACK_PROPS
    elif type_name in ("Clip", "AudioClip", "MidiClip"):
        safe = _SAFE_CLIP_PROPS
    else:
        safe = _SAFE_DEVICE_PROPS

    props = []
    for name in safe:
        try:
            val = getattr(obj, name)
            props.append({"name": name, "type": type(val).__name__, "writable": True})
        except Exception:
            pass

    return {"type": type_name, "properties": props}
