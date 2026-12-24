import socket
import struct
import json
import os

ROUTER_HOST = "127.0.0.1"
ROUTER_PORT = 8778
BINDINGS_FILE = "/tmp/push_bindings.json"

# In-memory binding state
_bindings = {}  # enc_idx -> {"track", "device", "param_idx", "name", "min", "max", "path"}


def _osc_pad(s):
    """Pad bytes to next 4-byte boundary with nulls."""
    r = len(s) % 4
    return s + b'\x00' * (4 - r if r else 4)


def _send_osc(address, *args):
    """Send an OSC message via UDP to the M4L PushRouter."""
    try:
        addr = _osc_pad(address.encode('utf-8') + b'\x00')
        tags = _osc_pad(b',' + b'i' * len(args) + b'\x00')
        data = b''.join(struct.pack('>i', int(a)) for a in args)
        packet = addr + tags + data
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.sendto(packet, (ROUTER_HOST, ROUTER_PORT))
        sock.close()
        return True
    except Exception as e:
        return str(e)


def _write_bindings_file():
    out = {}
    for i in range(8):
        if i in _bindings:
            out[str(i)] = _bindings[i]
        else:
            out[str(i)] = None
    try:
        with open(BINDINGS_FILE, "w") as f:
            json.dump(out, f)
    except Exception as e:
        pass


def bind_encoder(enc_idx, track_idx, device_idx, param_idx, name=None, pmin=0.0, pmax=1.0):
    """Bind a Push encoder to a specific device parameter."""
    enc_idx = int(enc_idx)
    if enc_idx < 0 or enc_idx > 7:
        return {"error": f"Encoder index must be 0-7, got {enc_idx}"}

    track_idx = int(track_idx)
    device_idx = int(device_idx)
    param_idx = int(param_idx)
    path = f"live_set tracks {track_idx} devices {device_idx} parameters {param_idx}"

    _bindings[enc_idx] = {
        "track": track_idx,
        "device": device_idx,
        "param_idx": param_idx,
        "name": name or f"param_{param_idx}",
        "min": float(pmin),
        "max": float(pmax),
        "path": path
    }
    _write_bindings_file()
    return {"ok": True, "enc": enc_idx, "bound_to": _bindings[enc_idx]}


def push_device(song, track_idx, device_idx, enc_start=0, param_start=1, count=8):
    """
    Auto-bind up to `count` parameters from a device to encoders starting at enc_start.
    Skips parameter index 0 (Device On/Off) by default via param_start=1.
    Returns list of bindings made.
    """
    track_idx = int(track_idx)
    device_idx = int(device_idx)
    enc_start = int(enc_start)
    param_start = int(param_start)
    count = int(count)

    try:
        device = song.tracks[track_idx].devices[device_idx]
    except (IndexError, AttributeError) as e:
        return {"error": f"Cannot access track {track_idx} device {device_idx}: {e}"}

    params = list(device.parameters)
    bindings_made = []
    enc_idx = enc_start

    for p_idx in range(param_start, len(params)):
        if enc_idx >= 8:
            break
        if enc_idx >= enc_start + count:
            break

        param = params[p_idx]
        result = bind_encoder(enc_idx, track_idx, device_idx, p_idx,
                              name=param.name, pmin=param.min, pmax=param.max)
        if "error" not in result:
            bindings_made.append({
                "encoder": enc_idx,
                "param_idx": p_idx,
                "name": param.name,
                "min": param.min,
                "max": param.max
            })
        enc_idx += 1

    return {"ok": True, "bindings": bindings_made}


def unbind_encoder(enc_idx):
    """Unbind a single encoder."""
    enc_idx = int(enc_idx)
    _send_osc("/unbind", enc_idx)
    _bindings.pop(enc_idx, None)
    _write_bindings_file()
    return {"ok": True, "unbound": enc_idx}


def clear_bindings():
    _bindings.clear()
    _write_bindings_file()
    return {"ok": True, "cleared": True}


def get_bindings():
    """Return current binding state."""
    result = {}
    for i in range(8):
        if i in _bindings:
            result[str(i)] = _bindings[i]
        else:
            result[str(i)] = None
    return result
