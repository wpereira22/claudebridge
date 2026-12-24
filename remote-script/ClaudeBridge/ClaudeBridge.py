import Live
import threading
import json
import os
import time
import traceback
import queue
import socket
import socketserver
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from _Framework.ControlSurface import ControlSurface

try:
    from ClaudeBridge import freesound_client
except ImportError:
    import freesound_client

try:
    from ClaudeBridge import rack_builder
except ImportError:
    import rack_builder

try:
    from ClaudeBridge import plugin_scanner
except ImportError:
    import plugin_scanner

try:
    from ClaudeBridge import session_layouts
except ImportError:
    import session_layouts

try:
    from ClaudeBridge import push_router
except ImportError:
    import push_router

try:
    from ClaudeBridge import lom_resolver
except ImportError:
    import lom_resolver

try:
    from ClaudeBridge import bridge_config
except ImportError:
    import bridge_config

try:
    from ClaudeBridge import access
except ImportError:
    import access

PORTS = range(8766, 8776)
# Bind address comes from config.json ("bind_host"). The default, "127.0.0.1",
# accepts connections from this machine only. Anything else needs a shared key;
# access.py holds the rules.
BIND_HOST = bridge_config.get("bind_host")
KEY_FILE = bridge_config.get("key_file")

REPLY_TIMEOUT = 5.0            # seconds a caller waits for Live's main thread
SOCKET_TIMEOUT = 10            # seconds a silent connection is kept open
MAX_BODY = 10 * 1024 * 1024    # bytes

# These routes only touch files or the network, never Live. They run on the
# request's own thread, so a slow download does not freeze Live's window.
OFF_MAIN_THREAD = {"search_freesound", "download_freesound",
                   "browse_samples", "browse_ni_presets"}
MAPPINGS_FILE = os.path.join(os.path.dirname(__file__), "midi_mappings.json")

def port_in_use(port):
    """True if something already answers on this port of this machine."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


class BridgeServer(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        # HTTPServer looks up the machine's own name here, which can stall
        # Live's startup for seconds. The name is not used for anything.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class Job:
    """One request waiting for Live's main thread."""

    def __init__(self, fn):
        self._fn = fn
        self._lock = threading.Lock()
        self._state = "waiting"
        self._done = threading.Event()
        self._result = None

    def __call__(self):
        with self._lock:
            if self._state == "abandoned":
                return
            self._state = "started"
        self._result = answer(self._fn)
        self._done.set()

    def wait(self, timeout):
        if self._done.wait(timeout):
            return self._result
        with self._lock:
            if self._state == "waiting":
                # Nobody is listening any more, so it must not run later.
                self._state = "abandoned"
                return {"error": "timeout", "detail": "Live was busy, nothing was changed. "
                                                      "Is a dialog open in Live?"}
        return {"error": "timeout", "detail": "Live is still working on it and may finish"}


def answer(fn):
    """Run fn and turn anything it raises into an error reply."""
    try:
        return fn()
    except KeyError as e:
        return {"error": f"missing or unknown field: {e}", "trace": traceback.format_exc()}
    except Exception as e:
        return {"error": str(e), "trace": traceback.format_exc()}


class ClaudeBridge(ControlSurface):
    def __init__(self, c_instance):
        super().__init__(c_instance)
        self._request_queue = queue.Queue()
        self._port = None
        self._server = None
        self._thread = None
        self._midi_mappings = self._load_mappings()
        self._midi_log = []  # debug: store last 20 received MIDI messages
        self._sysex_log = []  # debug: store last 20 received SysEx messages (raw bytes)
        self._build_map_count = 0
        self._later = []  # (time, function) pairs, run from update_display

        # ── New state: Tone Memory ──────────────────────────────────────────
        self._tones_dir = os.path.join(os.path.dirname(__file__), "tones")
        os.makedirs(self._tones_dir, exist_ok=True)

        # ── New state: Sample Scout ─────────────────────────────────────────
        self._sample_cache = {}
        self._sample_cache_lock = threading.Lock()
        self._sample_scan_thread = None

        # ── New state: Live Session Conductor ───────────────────────────────
        self._conductor_plan = []
        self._conductor_start_time = None
        self._conductor_stop_event = threading.Event()
        self._conductor_thread = None
        self._conductor_elapsed = 0.0

        self._start_server()

        # Kick off background sample scan
        self._sample_scan_thread = threading.Thread(
            target=self._start_sample_scanner, daemon=True
        )
        self._sample_scan_thread.start()

    # ── Persistence ──────────────────────────────────────────────────────────

    def _load_mappings(self):
        try:
            if os.path.exists(MAPPINGS_FILE):
                with open(MAPPINGS_FILE, "r") as f:
                    return json.load(f)
        except:
            pass
        return []

    def _save_mappings(self):
        try:
            with open(MAPPINGS_FILE, "w") as f:
                json.dump(self._midi_mappings, f, indent=2)
        except:
            pass

    # ── MIDI Map ─────────────────────────────────────────────────────────────

    def build_midi_map(self, midi_map_handle):
        self._build_map_count += 1
        self.log_message(f"[ClaudeBridge] build_midi_map called #{self._build_map_count}, {len(self._midi_mappings)} mappings")
        for m in self._midi_mappings:
            try:
                ch = int(m.get("channel", 1)) - 1
                cc = int(m["cc"])
                if m.get("action") != "param":
                    # Live only hands a CC to receive_midi if we ask for it here.
                    Live.MidiMap.forward_midi_cc(
                        self._c_instance.handle(), midi_map_handle, ch, cc
                    )
                    continue
                track = self.song().tracks[m["track"]]
                device = track.devices[m["device"]]
                param = self._find_param(device, m["param"])
                if param:
                    Live.MidiMap.map_midi_cc(
                        midi_map_handle, param, ch, cc,
                        Live.MidiMap.MapMode.absolute, False
                    )
            except Exception as e:
                self.log_message(f"[ClaudeBridge] map_midi_cc error: {e}")

    def receive_midi(self, midi_bytes):
        data = list(midi_bytes)
        is_sysex = len(data) > 0 and data[0] == 0xF0

        if not is_sysex:
            self._midi_log.append(data)
            if len(self._midi_log) > 20:
                self._midi_log.pop(0)
            self.log_message(f"[ClaudeBridge] receive_midi NON-SYSEX: {data}")
        else:
            hex_str = " ".join(f"{b:02X}" for b in data)
            self._sysex_log.append([hex_str, len(data)])
            if len(self._sysex_log) > 20:
                self._sysex_log.pop(0)
            self.log_message(f"[ClaudeBridge] SysEx received ({len(data)} bytes): {hex_str}")

            if len(data) >= 12 and data[0] == 0xF0 and data[-1] == 0xF7:
                if data[1:10] == [0x00, 0x00, 0x74, 0x01, 0x00, 0x4D, 0x43, 0x01, 0x00] and data[10] == 0x46:
                    btn_raw = data[11]
                    self.log_message(f"[ClaudeBridge] Blackstar pattern matched: btn_raw={btn_raw} (0x{btn_raw:02X})")
                    btn = btn_raw if btn_raw >= 1 else btn_raw + 1
                    self._handle_blackstar_button(btn, 127)
                    return
                else:
                    self.log_message(f"[ClaudeBridge] Unknown SysEx pattern, bytes 1-10: {[f'{b:02X}' for b in data[1:11]]}")
            return

        if len(midi_bytes) < 3:
            return
        status = midi_bytes[0]
        status_type = status & 0xF0
        channel = (status & 0x0F) + 1

        if status_type == 0xB0:
            cc = midi_bytes[1]
            value = midi_bytes[2]
        elif status_type == 0x90:
            cc = midi_bytes[1]
            value = midi_bytes[2]
        else:
            return

        if value == 0:
            return

        for m in self._midi_mappings:
            if m.get("channel") == channel and m.get("cc") == cc:
                action = m.get("action")
                try:
                    if action == "looper_cycle":
                        self._looper_cycle(m["track"], m["device"])
                    elif action == "looper_stop":
                        self._looper_set_state(m["track"], m["device"], 0.0)
                    elif action == "looper_undo":
                        self._looper_undo(m["track"], m["device"])
                    elif action == "looper_clear":
                        self._looper_clear(m["track"], m["device"])
                except Exception as e:
                    self.log_message(f"[ClaudeBridge] receive_midi error: {e}")

    # ── Blackstar SysEx Button Handler ───────────────────────────────────────

    def _handle_blackstar_button(self, btn, value):
        cc = 19 + btn
        for m in self._midi_mappings:
            if m.get("cc") == cc:
                action = m.get("action")
                try:
                    if action == "looper_cycle":
                        self._looper_cycle(m["track"], m["device"])
                    elif action == "looper_stop":
                        self._looper_set_state(m["track"], m["device"], 0.0)
                    elif action == "looper_undo":
                        self._looper_undo(m["track"], m["device"])
                    elif action == "looper_clear":
                        self._looper_clear(m["track"], m["device"])
                    elif action == "param":
                        track = self.song().tracks[m["track"]]
                        device = track.devices[m["device"]]
                        param = self._find_param(device, m["param"])
                        if param:
                            param.value = 0.0 if param.value > 0.5 else 1.0
                except Exception as e:
                    self.log_message(f"[ClaudeBridge] _handle_blackstar_button error: {e}")

    # ── Looper Helpers ───────────────────────────────────────────────────────

    def _looper_cycle(self, track_idx, device_idx):
        param = self._looper_state_param(track_idx, device_idx)
        if param:
            current = round(param.value)
            if current == 0:
                param.value = 1.0
            elif current == 1:
                param.value = 2.0
            elif current == 2:
                param.value = 3.0
            elif current == 3:
                param.value = 2.0

    def _looper_set_state(self, track_idx, device_idx, value):
        param = self._looper_state_param(track_idx, device_idx)
        if param:
            param.value = value

    def _looper_undo(self, track_idx, device_idx):
        track = self.song().tracks[track_idx]
        device = track.devices[device_idx]
        param = self._find_param(device, "Undo")
        if param:
            param.value = 1.0

    def _looper_clear(self, track_idx, device_idx):
        param = self._looper_state_param(track_idx, device_idx)
        if param:
            param.value = 0.0

    def _looper_state_param(self, track_idx, device_idx):
        track = self.song().tracks[track_idx]
        device = track.devices[device_idx]
        return self._find_param(device, "State")

    def _find_param(self, device, name):
        name_lower = name.lower()
        for p in device.parameters:
            if p.name.lower() == name_lower:
                return p
        return None

    # ── HTTP Server ──────────────────────────────────────────────────────────

    def _start_server(self):
        problem = bridge_config.read_file()[1]
        if problem:
            self.log_message(f"[ClaudeBridge] {problem}")
        try:
            key = access.load_key(KEY_FILE)
            access.check_bind(BIND_HOST, key)
        except access.AccessError as e:
            self._not_started(str(e))
            return

        reason = "every port from 8766 to 8775 is taken"
        for port in PORTS:
            if port_in_use(port):
                continue
            try:
                self._server = BridgeServer((BIND_HOST, port), self._make_handler(key))
            except OSError as e:
                reason = f"could not listen on {BIND_HOST}:{port} ({e})"
                continue
            self._port = port
            break
        else:
            self._not_started(reason)
            return

        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        self.log_message(f"[ClaudeBridge] listening on {BIND_HOST}:{self._port}, "
                         + ("key required" if key else "this machine only, no key"))

    def _not_started(self, reason):
        self.log_message(f"[ClaudeBridge] NOT STARTED: {reason}")
        try:
            self.show_message(f"ClaudeBridge not started: {reason}")
        except Exception:
            pass

    def _make_handler(self, key):
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            timeout = SOCKET_TIMEOUT
            server_version = "ClaudeBridge"
            sys_version = ""

            def log_message(self, format, *args):
                pass

            def do_GET(self):
                if self._allowed(0):
                    self._reply(200, bridge._run(self.path, {}))

            def do_POST(self):
                try:
                    length = int(self.headers.get("Content-Length", 0))
                except ValueError:
                    length = -1
                if not self._allowed(length):
                    return
                if not 0 <= length <= MAX_BODY:
                    return self._reply(413, {"error": "bad or too large Content-Length"})
                try:
                    body = json.loads(self.rfile.read(length)) if length else {}
                except ValueError as e:
                    return self._reply(400, {"error": f"the body is not valid JSON: {e}"})
                if not isinstance(body, dict):
                    return self._reply(400, {"error": "the body must be a JSON object"})
                self._reply(200, bridge._run(self.path, body))

            def _allowed(self, length):
                """Check the caller before anything it sent is used."""
                refusal = access.refuse(self.headers, key)
                if refusal is None:
                    return True
                if length > 0:  # empty the socket, or the reply may be lost
                    self.rfile.read(min(length, 65536))
                status, message = refusal
                self._reply(status, {"error": message})
                return False

            def _reply(self, status, data):
                try:
                    payload = json.dumps(data).encode()
                except (TypeError, ValueError) as e:
                    payload = json.dumps({"error": f"cannot write the answer as JSON: {e}"}).encode()
                self.send_response(status)
                if status == 401:
                    self.send_header("WWW-Authenticate", f'Bearer realm="{access.REALM}"')
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        return Handler

    def _run(self, path, body):
        """Answer one request. Called on the request's own thread."""
        route = urlparse(path).path.strip("/").split("/")[0]
        if route in OFF_MAIN_THREAD:
            return answer(lambda: self._handle_off_main(route, path, body))
        job = Job(lambda: self._handle(path, body))
        self._request_queue.put(job)
        return job.wait(REPLY_TIMEOUT)

    def _run_later(self, seconds, fn):
        self._later.append((time.monotonic() + seconds, fn))

    def update_display(self):
        try:
            while True:
                task = self._request_queue.get_nowait()
                task()
        except queue.Empty:
            pass

        now = time.monotonic()
        due = [fn for when, fn in self._later if when <= now]
        self._later = [(when, fn) for when, fn in self._later if when > now]
        for fn in due:
            result = answer(fn)
            if isinstance(result, dict) and "error" in result:
                self.log_message(f"[ClaudeBridge] {result['error']}")

    def _handle_off_main(self, route, path, body):
        """Routes that never touch Live. Safe on any thread."""
        qs = parse_qs(urlparse(path).query)

        if route == "browse_samples":
            q = qs.get("q", [""])[0].lower()
            bpm = qs.get("bpm", [""])[0]
            root = qs.get("root", [""])[0]

            if root:
                # Ad-hoc scan of provided folder
                results = self._scan_samples_folder(root)
            else:
                with self._sample_cache_lock:
                    results = list(self._sample_cache.get("default", []))
                    scan_complete = self._sample_cache.get("scan_complete", False)

            # Filter by query
            if q:
                results = [
                    s for s in results
                    if q in s["name"].lower() or q in s["folder"].lower()
                ]
            # Filter by bpm substring in filename
            if bpm:
                results = [s for s in results if bpm in s["name"]]

            results = results[:200]

            with self._sample_cache_lock:
                sc = self._sample_cache.get("scan_complete", False) if not root else True

            return {"samples": results, "count": len(results), "scan_complete": sc}

        # ── Freesound Sample Search ───────────────────────────────────────────
        # GET /search_freesound?q=indie+drums&duration_max=8&tag=loop

        elif route == "search_freesound":
            query = qs.get("q", [""])[0]
            if not query:
                return {"error": "q parameter required: /search_freesound?q=indie+drums"}
            duration_min = float(qs["duration_min"][0]) if "duration_min" in qs else None
            duration_max = float(qs["duration_max"][0]) if "duration_max" in qs else None
            tag = qs.get("tag", [None])[0]
            try:
                results = freesound_client.search(query, duration_min=duration_min,
                                                  duration_max=duration_max, tag=tag)
                return {"results": results, "count": len(results), "query": query}
            except FileNotFoundError as e:
                return {"error": str(e)}
            except Exception as e:
                return {"error": f"Freesound search failed: {e}"}

        # ── Freesound Sample Download ──────────────────────────────────────────
        # POST {sound_id: N, filename: "indie-kick-1"}

        elif route == "download_freesound":
            sound_id = int(body["sound_id"])
            filename = body.get("filename", f"freesound-{sound_id}")
            try:
                path = freesound_client.download(sound_id, filename)
                return {"ok": True, "path": path, "filename": os.path.basename(path)}
            except FileNotFoundError as e:
                return {"error": str(e)}
            except Exception as e:
                return {"error": f"Download failed: {e}"}

        elif route == "browse_ni_presets":
            # GET /browse_ni_presets?plugin=Massive&q=bass
            plugin_name = qs.get("plugin", ["Massive"])[0]
            query = qs.get("q", [None])[0]
            results = plugin_scanner.scan_ni_presets(plugin_name, query=query)
            return {"plugin": plugin_name, "query": query, "presets": results, "count": len(results)}

    def _handle(self, path, body):
        song = self.song()

        # Fix: strip query strings before route matching
        parsed_path = urlparse(path)
        parts = parsed_path.path.strip("/").split("/")
        route = parts[0] if parts else ""

        if route in OFF_MAIN_THREAD:  # reached from the conductor
            return self._handle_off_main(route, path, body)

        # ── MIDI Mapping ─────────────────────────────────────────────────────

        if route == "midi_map":
            cc = int(body["cc"])
            channel = int(body.get("channel", 1))
            self._midi_mappings = [
                m for m in self._midi_mappings
                if not (int(m["cc"]) == cc and int(m.get("channel", 1)) == channel)
            ]
            mapping = dict(body, cc=cc, channel=channel)
            self._midi_mappings.append(mapping)
            self._save_mappings()
            self.request_rebuild_midi_map()
            return {"ok": True, "mapping": mapping}

        elif route == "midi_unmap":
            cc = int(body["cc"])
            channel = int(body.get("channel", 1))
            self._midi_mappings = [
                m for m in self._midi_mappings
                if not (int(m["cc"]) == cc and int(m.get("channel", 1)) == channel)
            ]
            self._save_mappings()
            self.request_rebuild_midi_map()
            return {"ok": True}

        elif route == "midi_mappings":
            return {"mappings": self._midi_mappings}

        elif route == "midi_clear_all":
            self._midi_mappings = []
            self._save_mappings()
            self.request_rebuild_midi_map()
            return {"ok": True}

        elif route == "sysex_log":
            return {"sysex_log": self._sysex_log, "count": len(self._sysex_log)}

        elif route == "midi_debug":
            import inspect
            try:
                sig = str(inspect.signature(Live.MidiMap.forward_midi_cc))
            except:
                sig = "no signature"
            try:
                doc = str(Live.MidiMap.forward_midi_cc.__doc__)
            except:
                doc = "no doc"
            return {
                "build_map_count": self._build_map_count,
                "last_midi": self._midi_log,
                "mapping_count": len(self._midi_mappings),
                "forward_midi_cc_sig": sig,
                "forward_midi_cc_doc": doc,
            }

        # ── Track / Scene / Device ────────────────────────────────────────────

        elif route == "select_track":
            song.view.selected_track = song.tracks[int(body["index"])]
            return {"ok": True, "selected": song.tracks[int(body["index"])].name}

        elif route == "select_scene":
            song.view.selected_scene = song.scenes[int(body["index"])]
            return {"ok": True}

        elif route == "move_device":
            track = song.tracks[int(body["track"])]
            device = track.devices[int(body["from"])]
            return {"ok": True, "position": song.move_device(device, track, int(body["to"]))}

        elif route == "status":
            return {
                "bpm": song.tempo,
                "time_sig": f"{song.signature_numerator}/{song.signature_denominator}",
                "track_count": len(song.tracks),
                "return_count": len(song.return_tracks),
                "playing": song.is_playing,
            }

        elif route == "tracks":
            return {"tracks": [self._track_info(t, i) for i, t in enumerate(song.tracks)]}

        elif route == "set_tempo":
            song.tempo = float(body["bpm"])
            return {"bpm": song.tempo}

        elif route == "set_time_sig":
            song.signature_numerator = int(body["num"])
            song.signature_denominator = int(body["den"])
            return {"ok": True}

        elif route == "create_track":
            idx = int(body.get("index", len(song.tracks)))
            kind = body.get("type", "audio")
            if kind == "midi":
                song.create_midi_track(idx)
            else:
                song.create_audio_track(idx)
            track = song.tracks[idx]
            track.name = body.get("name", ("MIDI" if kind == "midi" else "Audio"))
            if "color" in body:
                track.color = int(body["color"])
            return {"index": idx, "name": track.name}

        elif route == "delete_track":
            song.delete_track(int(body["index"]))
            return {"ok": True}

        elif route == "delete_device":
            track = song.tracks[int(body["track"])]
            track.delete_device(int(body["device"]))
            return {"ok": True}

        elif route == "snapshot":
            # Complete session picture in one call
            tracks_data = []
            for i, t in enumerate(song.tracks):
                devices_data = []
                for di, d in enumerate(t.devices):
                    params = [
                        {"name": p.name, "value": round(p.value, 4), "min": p.min, "max": p.max, "enabled": p.is_enabled}
                        for p in d.parameters
                    ]
                    devices_data.append({"index": di, "name": d.name, "active": d.is_active, "params": params})

                clips_data = []
                for si, slot in enumerate(t.clip_slots):
                    if slot.has_clip:
                        clip = slot.clip
                        clip_info = {
                            "slot": si,
                            "name": clip.name,
                            "length": clip.length,
                            "playing": slot.is_playing,
                        }
                        if t.has_midi_input:
                            try:
                                notes = clip.get_notes(0, 0, clip.length, 128)
                                clip_info["notes"] = [
                                    {"pitch": n[0], "time": round(n[1], 3), "duration": round(n[2], 3), "velocity": n[3]}
                                    for n in notes
                                ]
                            except:
                                pass
                        clips_data.append(clip_info)

                tracks_data.append({
                    "index": i, "name": t.name,
                    "type": "midi" if t.has_midi_input else "audio",
                    "volume": round(t.mixer_device.volume.value, 4),
                    "pan": round(t.mixer_device.panning.value, 4),
                    "mute": t.mute, "solo": t.solo, "arm": t.arm,
                    "sends": [round(s.value, 4) for s in t.mixer_device.sends],
                    "devices": devices_data,
                    "clips": clips_data,
                })

            return_tracks_data = []
            for i, t in enumerate(song.return_tracks):
                return_tracks_data.append({
                    "index": i, "name": t.name,
                    "volume": round(t.mixer_device.volume.value, 4),
                    "devices": [{"index": di, "name": d.name, "active": d.is_active} for di, d in enumerate(t.devices)],
                })

            scenes_data = [
                {"index": i, "name": s.name, "tempo": s.tempo}
                for i, s in enumerate(song.scenes)
            ]

            return {
                "bpm": song.tempo,
                "time_sig": f"{song.signature_numerator}/{song.signature_denominator}",
                "playing": song.is_playing,
                "tracks": tracks_data,
                "return_tracks": return_tracks_data,
                "scenes": scenes_data,
                "scene_count": len(song.scenes),
                "track_count": len(song.tracks),
            }

        elif route == "browse":
            browser = Live.Application.get_application().browser
            result = {}
            for category_name, category in [
                ("audio_effects", browser.audio_effects),
                ("instruments", browser.instruments),
                ("midi_effects", browser.midi_effects),
            ]:
                items = []
                self._collect_items(category.children, items)
                result[category_name] = items
            return result

        elif route == "browse_library":
            # Browse Ableton's built-in browser tree: drums, sounds, samples, packs
            # GET /browse_library?category=drums&q=kick
            qs = parse_qs(parsed_path.query)
            category_name = qs.get("category", ["drums"])[0].lower()
            q = qs.get("q", [""])[0].lower()
            browser = Live.Application.get_application().browser

            category_map = {
                "drums":        lambda b: b.drums,
                "sounds":       lambda b: b.sounds,
                "instruments":  lambda b: b.instruments,
                "samples":      lambda b: b.samples,
                "packs":        lambda b: b.packs,
                "audio_effects":lambda b: b.audio_effects,
                "midi_effects": lambda b: b.midi_effects,
                "user_library": lambda b: b.user_library,
                # VST/AU instruments and effects. Live exposes these the same way
                # as the native categories; without this entry the only route to a
                # plugin is dragging it in by hand.
                "plugins":      lambda b: b.plugins,
            }
            if category_name not in category_map:
                return {"error": f"Unknown category '{category_name}'. Choose from: {list(category_map.keys())}"}

            root = category_map[category_name](browser)
            items = []
            self._collect_browser_items(root.children, items, q, max_results=300)
            return {"category": category_name, "q": q, "count": len(items), "items": items}

        elif route == "load_library_item":
            # Load a browser item by its URI into the selected track/slot
            # POST {track, slot, uri}  — uri comes from browse_library results
            track_idx = int(body["track"])
            slot_idx = int(body["slot"])
            uri = body.get("uri", "")
            browser = Live.Application.get_application().browser
            song.view.selected_track = song.tracks[track_idx]
            song.view.selected_scene = song.scenes[slot_idx]
            item = self._find_browser_item_by_uri(browser, uri)
            if item is None:
                return {"error": f"Item not found for uri: {uri}"}
            browser.load_item(item)
            return {"ok": True, "loaded": item.name, "track": song.tracks[track_idx].name, "slot": slot_idx}

        elif route == "load_device":
            track = song.tracks[int(body["track"])]
            song.view.selected_track = track
            name = body.get("name", "")
            browser = Live.Application.get_application().browser
            item = self._find_browser_item(browser, name)
            if item:
                browser.load_item(item)
                return {"ok": True, "loaded": name}
            return {"error": f"Device '{name}' not found"}

        elif route == "load_chain":
            track_idx = int(body["track"])
            track = song.tracks[track_idx]
            song.view.selected_track = track
            device_names = body.get("devices", [])
            browser = Live.Application.get_application().browser

            def make_loader(names):
                def load_next():
                    if not names:
                        return
                    name = names[0]
                    item = self._find_browser_item(browser, name)
                    if item:
                        song.view.selected_track = song.tracks[track_idx]
                        browser.load_item(item)
                    else:
                        self.log_message(f"[ClaudeBridge] load_chain: '{name}' not found")
                    remaining = names[1:]
                    if remaining:
                        self._run_later(0.6, make_loader(remaining))
                return load_next

            if device_names:
                self._run_later(0, make_loader(device_names))
            return {"ok": True, "track": track_idx, "queued": device_names}

        elif route == "set_track":
            t = song.tracks[int(body["index"])]
            if "name" in body: t.name = body["name"]
            if "volume" in body: t.mixer_device.volume.value = float(body["volume"])
            if "pan" in body: t.mixer_device.panning.value = float(body["pan"])
            if "mute" in body: t.mute = bool(body["mute"])
            if "solo" in body: t.solo = bool(body["solo"])
            if "arm" in body: t.arm = bool(body["arm"])
            if "color" in body: t.color = int(body["color"])
            if "monitoring" in body:
                t.current_monitoring_state = int(body["monitoring"])
            return self._track_info(t, int(body["index"]))

        elif route == "track" and len(parts) >= 3 and parts[2] == "devices":
            t = song.tracks[int(parts[1])]
            return {"devices": [self._device_info(d, i) for i, d in enumerate(t.devices)]}

        elif route == "track" and len(parts) >= 4 and parts[2] == "params":
            t = song.tracks[int(parts[1])]
            d = t.devices[int(parts[3])]
            return {"params": [{"name": p.name, "value": p.value, "min": p.min, "max": p.max} for p in d.parameters]}

        elif route == "inspect_param":
            # GET /inspect_param?track=N&device=N&param=N — introspect DeviceParameter attributes
            qs = parse_qs(parsed_path.query)
            track_idx = int(qs.get("track", [0])[0])
            device_idx = int(qs.get("device", [0])[0])
            param_idx = int(qs.get("param", [0])[0])
            p = song.tracks[track_idx].devices[device_idx].parameters[param_idx]
            attrs = {}
            for attr in dir(p):
                if attr.startswith("_"):
                    continue
                try:
                    val = getattr(p, attr)
                    if not callable(val):
                        attrs[attr] = str(val)
                except Exception as e:
                    attrs[attr] = f"ERROR: {e}"
            return {"param_name": p.name, "attributes": attrs}

        elif route == "set_device_param":
            track = song.tracks[int(body["track"])]
            device = track.devices[int(body["device"])]
            param_key = body["param"]
            value = float(body["value"])
            if isinstance(param_key, int):
                device.parameters[param_key].value = value
            else:
                for p in device.parameters:
                    if p.name.lower() == str(param_key).lower():
                        p.value = value
                        return {"ok": True, "param": p.name, "value": p.value}
                return {"error": f"Param '{param_key}' not found"}
            return {"ok": True}

        elif route == "set_send":
            track = song.tracks[int(body["track"])]
            track.mixer_device.sends[int(body["send"])].value = float(body["value"])
            return {"ok": True}

        elif route == "create_return":
            song.create_return_track()
            rt = song.return_tracks[-1]
            if "name" in body: rt.name = body["name"]
            return {"index": len(song.return_tracks) - 1, "name": rt.name}

        elif route == "create_clip":
            track = song.tracks[int(body["track"])]
            slot = track.clip_slots[int(body["slot"])]
            slot.create_clip(float(body.get("length", 4.0)))
            return {"ok": True}

        elif route == "add_notes":
            track = song.tracks[int(body["track"])]
            clip = track.clip_slots[int(body["slot"])].clip
            notes = body["notes"]
            # Use Live 11+ API (add_new_notes) to avoid MPE/legacy warning.
            # Fall back to the old select_all + replace_selected if unavailable.
            try:
                note_specs = tuple(
                    Live.Clip.MidiNoteSpecification(
                        start_time=n["time"],
                        duration=n["duration"],
                        pitch=n["pitch"],
                        velocity=n["velocity"],
                        mute=n.get("mute", False),
                    )
                    for n in notes
                )
                clip.add_new_notes(note_specs)
            except AttributeError:
                clip.select_all_notes()
                clip.replace_selected_notes(tuple(
                    (n["pitch"], n["time"], n["duration"], n["velocity"], n.get("mute", False))
                    for n in notes
                ))
            return {"ok": True, "note_count": len(notes)}

        elif route == "launch_clip":
            song.tracks[int(body["track"])].clip_slots[int(body["slot"])].fire()
            return {"ok": True}

        elif route == "launch_scene":
            song.scenes[int(body["scene"])].fire()
            return {"ok": True}

        elif route == "stop":
            song.stop_playing()
            return {"ok": True}

        elif route == "play":
            song.start_playing()
            return {"ok": True}

        elif route == "scenes":
            return {"scenes": [{"index": i, "name": s.name, "tempo": s.tempo} for i, s in enumerate(song.scenes)]}

        elif route == "create_scene":
            idx = int(body.get("index", len(song.scenes)))
            song.create_scene(idx)
            song.scenes[idx].name = body.get("name", "")
            return {"ok": True, "index": idx}

        elif route == "set_scene":
            s = song.scenes[int(body["index"])]
            if "name" in body: s.name = body["name"]
            if "tempo" in body: s.tempo = float(body["tempo"])
            return {"ok": True}

        elif route == "duplicate_scene":
            song.duplicate_scene(int(body["index"]))
            return {"ok": True}

        elif route == "set_clip":
            track = song.tracks[int(body["track"])]
            clip = track.clip_slots[int(body["slot"])].clip
            if "name" in body: clip.name = body["name"]
            if "color" in body: clip.color = int(body["color"])
            if "loop_start" in body: clip.loop_start = float(body["loop_start"])
            if "loop_end" in body: clip.loop_end = float(body["loop_end"])
            return {"ok": True}

        elif route == "duplicate_clip":
            track = song.tracks[int(body["track"])]
            track.clip_slots[int(body["slot"])].duplicate_clip_to(
                track.clip_slots[int(body["to_slot"])]
            )
            return {"ok": True}

        elif route == "slots":
            track = song.tracks[int(parts[1])] if len(parts) > 1 else None
            if not track:
                return {"error": "track index required: /slots/N"}
            slots = []
            for i, s in enumerate(track.clip_slots):
                slots.append({
                    "index": i,
                    "has_clip": s.has_clip,
                    "name": s.clip.name if s.has_clip else None,
                    "length": s.clip.length if s.has_clip else None,
                    "playing": s.is_playing,
                })
            return {"slots": slots}

        elif route == "load_sample":
            track = song.tracks[int(body["track"])]
            slot = track.clip_slots[int(body["slot"])]
            path = body["path"]
            if not os.path.exists(path):
                return {"error": f"File not found: {path}"}
            if slot.has_clip:
                slot.delete_clip()
            slot.create_audio_clip(path)
            return {"ok": True, "loaded": os.path.basename(path)}

        elif route == "get_inputs":
            inputs = [{"name": i.display_name, "index": idx}
                      for idx, i in enumerate(song.tracks[0].available_input_routing_types)]
            return {"inputs": inputs}

        elif route == "set_input":
            track = song.tracks[int(body["track"])]
            for rt in track.available_input_routing_types:
                if rt.display_name == body["name"]:
                    track.input_routing_type = rt
                    return {"ok": True, "input": rt.display_name}
            return {"error": f"Input '{body['name']}' not found"}

        # ── Tone Memory ───────────────────────────────────────────────────────

        elif route == "save_tone":
            name = body.get("name", "")
            if not name:
                return {"error": "name required"}
            tone = {}
            for track in song.tracks:
                for device in track.devices:
                    key = f"{track.name}::{device.name}"
                    params = {}
                    for p in device.parameters:
                        if p.is_enabled:
                            params[p.name] = p.value
                    if params:
                        tone[key] = params
            tone_path = os.path.join(self._tones_dir, access.safe_name(name) + ".json")
            with open(tone_path, "w") as f:
                json.dump(tone, f, indent=2)
            return {"ok": True, "name": name, "devices_snapshotted": len(tone)}

        elif route == "load_tone":
            name = body.get("name", "")
            tone_path = os.path.join(self._tones_dir, access.safe_name(name) + ".json")
            if not os.path.exists(tone_path):
                return {"error": f"Tone '{name}' not found"}
            with open(tone_path, "r") as f:
                tone = json.load(f)
            applied = 0
            skipped = 0
            for track in song.tracks:
                for device in track.devices:
                    key = f"{track.name}::{device.name}"
                    if key not in tone:
                        continue
                    saved_params = tone[key]
                    for p in device.parameters:
                        if p.name in saved_params:
                            try:
                                p.value = saved_params[p.name]
                                applied += 1
                            except:
                                skipped += 1
            return {"ok": True, "applied": applied, "skipped": skipped}

        elif route == "list_tones":
            try:
                names = sorted([
                    f[:-5] for f in os.listdir(self._tones_dir)
                    if f.endswith(".json")
                ])
            except:
                names = []
            return {"tones": names, "count": len(names)}

        elif route == "delete_tone":
            name = body.get("name", "")
            tone_path = os.path.join(self._tones_dir, access.safe_name(name) + ".json")
            if not os.path.exists(tone_path):
                return {"error": f"Tone '{name}' not found"}
            os.remove(tone_path)
            return {"ok": True, "deleted": name}

        # ── Sample Scout ──────────────────────────────────────────────────────

        elif route == "load_audio_clip":
            track_idx = int(body["track"])
            slot_idx = int(body["slot"])
            path = body["path"]
            if not os.path.exists(path):
                return {"error": f"File not found: {path}"}
            track = song.tracks[track_idx]
            if track.has_midi_input:
                return {"error": "Track is MIDI, need an audio track"}
            slot = track.clip_slots[slot_idx]
            if slot.has_clip:
                slot.delete_clip()
            slot.create_audio_clip(path)
            return {"ok": True, "loaded": os.path.basename(path), "track": track.name, "slot": slot_idx}

        # ── Mix Engineer ──────────────────────────────────────────────────────

        elif route == "auto_mix":
            style = body.get("style", "studio")
            presets = {
                "studio":           {"reverb": 0.40, "delay": 0.35, "compressor_ratio": 8.0, "volume": 0.80},
                "live_performance": {"reverb": 0.25, "delay": 0.20, "compressor_ratio": 6.0, "volume": 0.85},
                "intimate":         {"reverb": 0.20, "delay": 0.15, "compressor_ratio": 4.0, "volume": 0.70},
            }
            if style not in presets:
                return {"error": f"Unknown style '{style}'. Use: studio, live_performance, intimate"}
            limits = presets[style]
            changes = []

            for track in song.tracks:
                # Clamp mixer volume
                vol_param = track.mixer_device.volume
                old_vol = vol_param.value
                if old_vol > limits["volume"]:
                    vol_param.value = limits["volume"]
                    changes.append({
                        "track": track.name, "device": "Mixer",
                        "param": "Volume", "old": old_vol, "new": limits["volume"]
                    })

                for device in track.devices:
                    device_name_lower = device.name.lower()
                    for p in device.parameters:
                        if not p.is_enabled:
                            continue
                        param_lower = p.name.lower()
                        limit = None

                        # Reverb / Hybrid Reverb dry/wet
                        if "reverb" in device_name_lower and param_lower in ("dry/wet", "drywet"):
                            limit = limits["reverb"]
                        # Delay / Echo dry/wet
                        elif any(x in device_name_lower for x in ("delay", "echo")) and param_lower in ("dry/wet", "drywet"):
                            limit = limits["delay"]
                        # Compressor ratio
                        elif "compressor" in device_name_lower and param_lower == "ratio":
                            limit = limits["compressor_ratio"]

                        if limit is not None and p.value > limit:
                            old = p.value
                            try:
                                p.value = limit
                                changes.append({
                                    "track": track.name, "device": device.name,
                                    "param": p.name, "old": old, "new": limit
                                })
                            except:
                                pass

            return {"ok": True, "style": style, "changes": changes}

        # ── Smart Loop Arrangement ────────────────────────────────────────────

        elif route == "arrange_scenes":
            structure = body.get("structure", [])
            track_roles = body.get("track_roles", {})  # {"0": "guitar", "1": "vocal"}
            source_scene_idx = int(body.get("source_scene", 0))

            if not structure:
                return {"error": "structure is required"}

            # Mute rules: role -> set of sections where it should be muted
            MUTE_RULES = {
                "vocal":  {"verse"},
                "guitar": {"bridge"},
                "pad":    {"chorus"},
            }

            scenes_created = 0
            for section in structure:
                new_idx = len(song.scenes)
                song.create_scene(new_idx)
                song.scenes[new_idx].name = section
                scenes_created += 1

                # Duplicate clips from source_scene to new scene
                for track_idx, track in enumerate(song.tracks):
                    try:
                        source_slot = track.clip_slots[source_scene_idx]
                        if source_slot.has_clip:
                            source_slot.duplicate_clip_to(track.clip_slots[new_idx])
                            # Apply mute based on role
                            role = track_roles.get(str(track_idx), "")
                            mute_sections = MUTE_RULES.get(role, set())
                            if section.lower() in mute_sections:
                                clip = track.clip_slots[new_idx].clip
                                if clip:
                                    clip.muted = True
                    except:
                        pass

            return {"ok": True, "scenes_created": scenes_created, "structure": structure}

        # ── Live Session Conductor ─────────────────────────────────────────────

        elif route == "start_conductor":
            if self._conductor_thread and self._conductor_thread.is_alive():
                return {"error": "already running"}
            plan = body.get("plan", [])
            self._conductor_plan = sorted(plan, key=lambda a: a.get("at", 0))
            self._conductor_stop_event.clear()
            self._conductor_elapsed = 0.0
            self._conductor_start_time = time.time()
            self._conductor_thread = threading.Thread(
                target=self._run_conductor, daemon=True
            )
            self._conductor_thread.start()
            return {"ok": True, "actions": len(self._conductor_plan)}

        elif route == "stop_conductor":
            self._conductor_stop_event.set()
            return {"ok": True}

        elif route == "conductor_status":
            running = bool(self._conductor_thread and self._conductor_thread.is_alive())
            if self._conductor_start_time and running:
                elapsed = time.time() - self._conductor_start_time
            else:
                elapsed = self._conductor_elapsed
            upcoming = [
                a for a in self._conductor_plan if a.get("at", 0) > elapsed
            ][:5]
            return {
                "running": running,
                "elapsed": elapsed,
                "upcoming": upcoming,
            }

        # ── Looper Control ────────────────────────────────────────────────────
        # POST {track, device, action: "record"|"play"|"overdub"|"stop"|"cycle"|"undo"|"clear"|"state"}
        elif route == "looper_control":
            track_idx = int(body["track"])
            device_idx = int(body["device"])
            action = body.get("action", "")
            if action == "record":
                self._looper_set_state(track_idx, device_idx, 1.0)
            elif action == "play":
                self._looper_set_state(track_idx, device_idx, 2.0)
            elif action == "overdub":
                self._looper_set_state(track_idx, device_idx, 3.0)
            elif action == "stop":
                self._looper_set_state(track_idx, device_idx, 0.0)
            elif action == "cycle":
                self._looper_cycle(track_idx, device_idx)
            elif action == "undo":
                self._looper_undo(track_idx, device_idx)
            elif action == "clear":
                self._looper_clear(track_idx, device_idx)
            elif action == "state":
                param = self._looper_state_param(track_idx, device_idx)
                state_map = {0: "stop", 1: "record", 2: "play", 3: "overdub"}
                val = round(param.value) if param else -1
                return {"state": state_map.get(val, "unknown"), "value": val if val >= 0 else None}
            else:
                return {"error": f"Unknown looper action '{action}'. Use: record, play, overdub, stop, cycle, undo, clear, state"}
            param = self._looper_state_param(track_idx, device_idx)
            state_map = {0: "stop", 1: "record", 2: "play", 3: "overdub"}
            val = round(param.value) if param else -1
            return {"ok": True, "action": action, "state": state_map.get(val, "unknown")}

        # ── Duplicate Track ───────────────────────────────────────────────────
        # POST {index}
        elif route == "duplicate_track":
            idx = int(body["index"])
            song.duplicate_track(idx)
            new_idx = idx + 1
            new_track = song.tracks[new_idx]
            return {"ok": True, "original": idx, "new_index": new_idx, "name": new_track.name}

        # ── Clear Clip ────────────────────────────────────────────────────────
        # POST {track, slot}  — removes all MIDI notes, leaves clip intact
        elif route == "clear_clip":
            track = song.tracks[int(body["track"])]
            clip = track.clip_slots[int(body["slot"])].clip
            try:
                clip.remove_notes_extended(0, 128, 0, clip.length)
            except AttributeError:
                clip.select_all_notes()
                clip.delete_selected_notes()
            return {"ok": True}

        # ── Quantize Clip ─────────────────────────────────────────────────────
        # POST {track, slot, grid: "bar"|"1/2"|"1/4"|"1/8"|"1/16"|"1/32", amount: 0.0-1.0}
        elif route == "quantize_clip":
            track = song.tracks[int(body["track"])]
            clip = track.clip_slots[int(body["slot"])].clip
            grid = body.get("grid", "1/16")
            amount = float(body.get("amount", 1.0))
            grid_map = {"bar": 4, "1/2": 5, "1/4": 6, "1/8": 7, "1/16": 8, "1/32": 9}
            q_val = grid_map.get(grid, 8)
            clip.quantize(q_val, amount)
            return {"ok": True, "grid": grid, "amount": amount}

        # ── Set Clip Pitch ────────────────────────────────────────────────────
        # POST {track, slot, coarse: int (-48 to 48), fine: float (-50 to 50)}
        # Audio clips: sets pitch_coarse/pitch_fine directly
        # MIDI clips: transposes all notes by coarse semitones (fine ignored)
        elif route == "set_clip_pitch":
            track = song.tracks[int(body["track"])]
            slot = track.clip_slots[int(body["slot"])]
            clip = slot.clip
            coarse = int(body.get("coarse", 0))
            fine = float(body.get("fine", 0.0))
            if track.has_midi_input:
                # MIDI: shift all note pitches
                if coarse == 0:
                    return {"ok": True, "type": "midi", "coarse": 0, "note": "no change"}
                notes = clip.get_notes(0, 0, clip.length, 128)
                try:
                    clip.remove_notes_extended(0, 128, 0, clip.length)
                except AttributeError:
                    clip.select_all_notes()
                    clip.delete_selected_notes()
                new_notes = tuple(
                    Live.Clip.MidiNoteSpecification(
                        start_time=n[1],
                        duration=n[2],
                        pitch=max(0, min(127, n[0] + coarse)),
                        velocity=n[3],
                        mute=n[4] if len(n) > 4 else False,
                    )
                    for n in notes
                )
                clip.add_new_notes(new_notes)
                return {"ok": True, "type": "midi", "coarse": coarse, "notes_shifted": len(new_notes)}
            else:
                # Audio: use native pitch properties
                if "coarse" in body:
                    clip.pitch_coarse = coarse
                if "fine" in body:
                    clip.pitch_fine = fine
                return {"ok": True, "type": "audio", "coarse": clip.pitch_coarse, "fine": clip.pitch_fine}

        # ── Get Meter Levels ──────────────────────────────────────────────────
        # GET — snapshot of all track output meter levels right now
        elif route == "get_meter_levels":
            levels = []
            for i, t in enumerate(song.tracks):
                try:
                    l = round(t.output_meter_left, 4)
                    r = round(t.output_meter_right, 4)
                    levels.append({"index": i, "name": t.name, "left": l, "right": r, "peak": round(max(l, r), 4)})
                except:
                    levels.append({"index": i, "name": t.name, "left": 0, "right": 0, "peak": 0})
            try:
                master = song.master_track
                l = round(master.output_meter_left, 4)
                r = round(master.output_meter_right, 4)
                levels.append({"index": "master", "name": "Master", "left": l, "right": r, "peak": round(max(l, r), 4)})
            except:
                pass
            return {"levels": levels}

        elif route == "debug_arm":
            idx = int(body["index"])
            t = song.tracks[idx]
            before = t.arm
            try:
                t.arm = True
            except Exception as e:
                return {"error": str(e), "before": before}
            after = t.arm
            can = getattr(t, "can_be_armed", "n/a")
            excl = getattr(song, "exclusive_arm", "n/a")
            inp_type = getattr(t.input_routing_type, "display_name", "n/a") if hasattr(t, "input_routing_type") else "n/a"
            avail = [r.display_name for r in getattr(t, "available_input_routing_types", [])]
            return {"before": before, "after": after, "can_be_armed": can,
                    "exclusive_arm": excl, "input_routing": inp_type, "available_inputs": avail}

        elif route == "arm_track":
            results = []
            indices = body.get("indices", [body["index"]] if "index" in body else [])
            armed = bool(body.get("arm", True))
            monitoring = body.get("monitoring", 1)  # 1 = Auto
            # Disable exclusive arm so multiple tracks can be armed at once
            try:
                song.exclusive_arm = False
            except:
                pass
            for idx in indices:
                t = song.tracks[int(idx)]
                can_arm = getattr(t, "can_be_armed", True)
                entry = {"index": idx, "name": t.name, "can_be_armed": can_arm}
                if not can_arm:
                    entry["error"] = "Track cannot be armed (no audio input configured — check Ableton Preferences > Audio)"
                    entry["arm"] = False
                    results.append(entry)
                    continue
                try:
                    t.arm = armed
                except Exception as e:
                    entry["error"] = str(e)
                    entry["arm"] = t.arm
                    results.append(entry)
                    continue
                try:
                    t.current_monitoring_state = int(monitoring)
                except:
                    pass
                entry["arm"] = t.arm
                entry["monitoring"] = monitoring
                results.append(entry)
            return {"results": results}

        # ── Rack Templates ────────────────────────────────────────────────────

        elif route == "list_rack_templates":
            return {"templates": rack_builder.list_templates()}

        elif route == "load_rack_template":
            # POST {track: N, template: "vocal"|"guitar"|"drums"}
            track_idx = int(body["track"])
            template_name = body.get("template", "")
            if not template_name:
                return {"error": "template required. Use list_rack_templates to see options."}
            browser = Live.Application.get_application().browser
            return rack_builder.load_rack_template(song, browser, track_idx, template_name)

        elif route == "get_macros":
            # GET /get_macros?track=N&device=N
            qs = parse_qs(parsed_path.query)
            track_idx = int(qs.get("track", [0])[0])
            device_idx = int(qs.get("device", [0])[0])
            return rack_builder.get_macro_info(song, track_idx, device_idx)

        elif route == "set_macro":
            # POST {track: N, device: N, macro: 0-7, value: 0.0-1.0}
            return rack_builder.set_macro_value(
                song,
                int(body["track"]),
                int(body["device"]),
                int(body["macro"]),
                float(body["value"])
            )

        elif route == "select_device":
            # POST {track: N, device: N} — selects track+device so Push Device view shows it
            track = song.tracks[int(body["track"])]
            song.view.selected_track = track
            device = track.devices[int(body["device"])]
            song.view.select_device(device)
            return {"ok": True, "track": track.name, "device": device.name}

        # ── Plugin Discovery ──────────────────────────────────────────────────

        elif route == "installed_plugins":
            browser = Live.Application.get_application().browser
            plugins = plugin_scanner.scan_browser_plugins(browser)
            saved_to = plugin_scanner.save_plugin_inventory(plugins)
            return {"plugins": plugins, "count": len(plugins), "saved_to": saved_to}

        # ── Session Layouts ───────────────────────────────────────────────────

        elif route == "apply_layout":
            name = body.get("name", "")
            if not name:
                return {"error": "name required", "available": session_layouts.list_layouts()}
            return session_layouts.apply_layout(song, name)

        elif route == "save_layout":
            name = body.get("name", "")
            if not name:
                return {"error": "name required"}
            path = session_layouts.save_layout(song, name)
            return {"ok": True, "name": name, "saved_to": path}

        elif route == "list_layouts":
            return {"layouts": session_layouts.list_layouts()}

        # ── MIDI Keyboard Track Setup ─────────────────────────────────────────
        # POST {synth: "Operator", track_name: "Keys", backing_chord: "F C Dm Bb", slot: 0}

        elif route == "setup_keyboard_track":
            synth_name = body.get("synth", "Operator")
            track_name = body.get("track_name", "Keys")
            backing_chord = body.get("backing_chord", None)
            slot_for_chord = int(body.get("slot", 0))

            # Find or create a MIDI track
            midi_track = None
            midi_track_idx = None
            for i, t in enumerate(song.tracks):
                if t.has_midi_input and track_name.lower() in t.name.lower():
                    midi_track = t
                    midi_track_idx = i
                    break

            if midi_track is None:
                idx = len(song.tracks)
                song.create_midi_track(idx)
                midi_track = song.tracks[idx]
                midi_track.name = track_name
                midi_track_idx = idx

            # Select track and load synth
            song.view.selected_track = midi_track
            browser = Live.Application.get_application().browser
            item = self._find_browser_item(browser, synth_name)
            if item:
                browser.load_item(item)
            else:
                return {"error": f"Synth '{synth_name}' not found in browser"}

            # Arm it and monitor the input, so the keyboard is heard straight away
            try:
                song.exclusive_arm = False
            except Exception:
                pass
            midi_track.arm = True
            midi_track.current_monitoring_state = 0  # 0=In, 1=Auto, 2=Off

            result = {
                "ok": True,
                "track": midi_track.name,
                "track_index": midi_track_idx,
                "synth": synth_name,
            }

            # Optionally drop in a chord backing clip
            if backing_chord:
                CHORD_MIDI = {
                    "F":  [65, 69, 72],
                    "C":  [72, 76, 79],
                    "Dm": [62, 65, 69],
                    "Am": [69, 72, 76],
                    "Bb": [70, 74, 77],
                    "Gm": [67, 70, 74],
                    "G":  [67, 71, 74],
                    "Em": [64, 67, 71],
                }
                chords = [c.strip() for c in backing_chord.replace(",", " ").split() if c.strip()]
                beats_per_chord = 2.0
                clip_length = len(chords) * beats_per_chord

                slot = midi_track.clip_slots[slot_for_chord]
                if slot.has_clip:
                    slot.delete_clip()
                slot.create_clip(clip_length)
                clip = slot.clip

                notes = []
                for i, chord_name in enumerate(chords):
                    pitches = CHORD_MIDI.get(chord_name, [60, 64, 67])
                    for pitch in pitches:
                        notes.append(
                            Live.Clip.MidiNoteSpecification(
                                start_time=i * beats_per_chord,
                                duration=beats_per_chord - 0.1,
                                pitch=pitch,
                                velocity=80,
                                mute=False,
                            )
                        )
                clip.add_new_notes(tuple(notes))
                clip.name = backing_chord
                result["backing_clip"] = {"slot": slot_for_chord, "chords": chords, "length": clip_length}

            return result

        elif route == "bind_push_encoder":
            enc_idx = int(body.get("encoder", 0))
            track_idx = int(body.get("track", 0))
            device_idx = int(body.get("device", 0))
            param_idx = int(body.get("param", 1))
            try:
                p = song.tracks[track_idx].devices[device_idx].parameters[param_idx]
                name = p.name
                pmin = float(body.get("min", p.min))
                pmax = float(body.get("max", p.max))
            except Exception:
                name = None
                pmin = float(body.get("min", 0.0))
                pmax = float(body.get("max", 1.0))
            return push_router.bind_encoder(enc_idx, track_idx, device_idx, param_idx,
                                            name=name, pmin=pmin, pmax=pmax)

        elif route == "push_device":
            track_idx = int(body.get("track", 0))
            device_idx = int(body.get("device", 0))
            enc_start = int(body.get("enc_start", 0))
            param_start = int(body.get("param_start", 1))
            count = int(body.get("count", 8))
            return push_router.push_device(song, track_idx, device_idx, enc_start, param_start, count)

        elif route == "unbind_push_encoder":
            enc_idx = int(body.get("encoder", 0))
            return push_router.unbind_encoder(enc_idx)

        elif route == "clear_push_bindings":
            return push_router.clear_bindings()

        elif route == "get_push_bindings":
            return push_router.get_bindings()

        # ── Generic LOM Proxy ─────────────────────────────────────────────────

        elif route == "lom":
            sub = parts[1] if len(parts) > 1 else None
            if sub == "schema":
                qs = parse_qs(parsed_path.query)
                path = qs.get("path", ["song"])[0]
                root = self.song() if path == "song" else lom_resolver.resolve(self.song(), path)
                return lom_resolver.schema(root)
            else:
                qs = parse_qs(parsed_path.query)
                if body is not None and "path" in body:
                    # POST — write
                    path = body["path"]
                    value = body["value"]
                    lom_resolver.set_value(self.song(), path, value)
                    return {"ok": True}
                else:
                    # GET — read
                    path = qs.get("path", [""])[0]
                    if not path:
                        return {"error": "path required"}
                    obj = lom_resolver.resolve(self.song(), path)
                    return {"value": lom_resolver.serialize(obj)}

        else:
            return {"error": f"Unknown route: {path}"}

    # ── Conductor Thread ──────────────────────────────────────────────────────

    def _run_conductor(self):
        executed = set()
        start = self._conductor_start_time or time.time()
        while not self._conductor_stop_event.is_set():
            elapsed = time.time() - start
            self._conductor_elapsed = elapsed

            for i, action in enumerate(self._conductor_plan):
                if i in executed:
                    continue
                if action.get("at", 0) <= elapsed:
                    executed.add(i)
                    action_route = "/" + action.get("action", "")
                    action_body = {k: v for k, v in action.items() if k not in ("at", "action")}

                    def make_task(r, b):
                        def task():
                            try:
                                self._handle(r, b)
                            except Exception as e:
                                self.log_message(f"[ClaudeBridge] conductor action error: {e}")
                        return task

                    self._request_queue.put(make_task(action_route, action_body))

            if len(executed) >= len(self._conductor_plan):
                break

            self._conductor_stop_event.wait(0.5)

        self._conductor_elapsed = time.time() - start

    # ── Sample Scanner ────────────────────────────────────────────────────────

    def _start_sample_scanner(self):
        # Folders come from config.json ("sample_dirs"); see bridge_config.DEFAULTS.
        scan_dirs = [os.path.expanduser(d) for d in bridge_config.get("sample_dirs")]
        results = []
        for base in scan_dirs:
            if os.path.isdir(base):
                results.extend(self._scan_samples_folder(base))
        # One folder can sit inside another, so list each file once.
        results = list({r["path"]: r for r in results}.values())

        with self._sample_cache_lock:
            self._sample_cache["default"] = results
            self._sample_cache["scan_complete"] = True

        self.log_message(f"[ClaudeBridge] Sample scan complete: {len(results)} files found")

    def _scan_samples_folder(self, base):
        AUDIO_EXTS = {".wav", ".aif", ".aiff", ".mp3", ".flac", ".ogg"}
        results = []
        try:
            for root, dirs, files in os.walk(base):
                # Skip hidden dirs
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for fname in files:
                    ext = os.path.splitext(fname)[1].lower()
                    if ext in AUDIO_EXTS:
                        results.append({
                            "path": os.path.join(root, fname),
                            "name": fname,
                            "folder": os.path.basename(root),
                        })
        except:
            pass
        return results

    # ── Browser Helpers ───────────────────────────────────────────────────────

    def _collect_browser_items(self, items, result, q="", depth=0, max_results=300):
        """Recursively collect browser items, optionally filtering by query string."""
        if depth > 6 or len(result) >= max_results:
            return
        for item in items:
            if len(result) >= max_results:
                break
            if item.is_folder:
                try:
                    self._collect_browser_items(item.children, result, q, depth + 1, max_results)
                except:
                    pass
            else:
                name = item.name or ""
                if not q or q in name.lower():
                    entry = {"name": name}
                    try:
                        entry["uri"] = item.uri
                    except:
                        pass
                    result.append(entry)

    def _find_browser_item_by_uri(self, browser, uri, depth=0):
        """Search all browser categories for an item matching the given URI."""
        categories = []
        # "plugins" must be here too — browse_library can return a plugin URI,
        # and without this root the loader reports "Item not found" for it.
        for attr in ("drums", "sounds", "samples", "instruments", "packs",
                     "audio_effects", "midi_effects", "user_library", "plugins"):
            try:
                categories.append(getattr(browser, attr))
            except:
                pass
        for cat in categories:
            try:
                result = self._search_items_by_uri(cat.children, uri)
                if result:
                    return result
            except:
                pass
        return None

    def _search_items_by_uri(self, items, uri, depth=0):
        if depth > 6:
            return None
        for item in items:
            try:
                if item.uri == uri:
                    return item
            except:
                pass
            if item.is_folder:
                try:
                    result = self._search_items_by_uri(item.children, uri, depth + 1)
                    if result:
                        return result
                except:
                    pass
        return None

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _track_info(self, t, i):
        return {
            "index": i,
            "name": t.name,
            "type": "midi" if t.has_midi_input else "audio",
            "mute": t.mute,
            "solo": t.solo,
            "arm": t.arm,
            "volume": t.mixer_device.volume.value,
            "pan": t.mixer_device.panning.value,
            "device_count": len(t.devices),
            "color": t.color,
        }

    def _device_info(self, d, i):
        return {
            "index": i,
            "name": d.name,
            "type": str(d.type),
            "active": d.is_active,
            "param_count": len(d.parameters),
        }

    def _collect_items(self, items, result, depth=0):
        if depth > 4:
            return
        for item in items:
            if item.is_folder:
                try:
                    self._collect_items(item.children, result, depth + 1)
                except:
                    pass
            else:
                result.append(item.name)

    def _find_browser_item(self, browser, name):
        name_lower = name.lower()
        # Including plugins lets load_device take a VST/AU by name — e.g.
        # {"name": "Kontakt 7"} — exactly like a native device.
        for category in [browser.audio_effects, browser.instruments,
                         browser.midi_effects, browser.plugins]:
            try:
                result = self._search_items(category.children, name_lower)
                if result:
                    return result
            except:
                pass
        return None

    def _search_items(self, items, name_lower, depth=0):
        if depth > 5:
            return None
        for item in items:
            if item.name.lower() == name_lower:
                return item
            if item.is_folder:
                try:
                    result = self._search_items(item.children, name_lower, depth + 1)
                    if result:
                        return result
                except:
                    pass
        return None

    def disconnect(self):
        self._conductor_stop_event.set()
        if self._server:
            self._server.shutdown()
            self._server.server_close()  # free the port so a reloaded script reuses it
        super().disconnect()
