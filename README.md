![ClaudeBridge: an annotated terminal example and a diagram of how a request reaches Live](docs/preview.png)

# ClaudeBridge

An Ableton Live 12 MIDI Remote Script that exposes the Live Object Model as a local HTTP API, so an agent or a shell script can drive Ableton.

The image above is an illustration built from made-up track names, not a recording. A shot list for a real screen recording is in [docs/CLIP.md](docs/CLIP.md).

Not affiliated with or endorsed by Ableton or Anthropic.

## What it does

- Runs inside Live as a Control Surface and answers JSON over HTTP on port 8766.
- 82 named routes for common jobs: transport, tracks, scenes, clips and MIDI notes, devices and parameters, Live's browser, saved device snapshots, session layouts.
- A generic `/lom` proxy that reads or writes any property reachable from the song by a path such as `tracks[0].mixer_device.volume.value`.
- A small TypeScript CLI, `cb`, that finds the port and wraps the generic endpoints.
- An agent skill (`skill/ableton-producer/SKILL.md`) that teaches a coding agent the routes and the order they must be called in.

## How it works

```mermaid
flowchart LR
  A[agent / curl / cb] -- HTTP + JSON --> B[HTTP server thread inside Live]
  B -- queue --> C[Live main thread: update_display]
  C --> D[Live Object Model]
  D -- result --> B
```

Live loads `ClaudeBridge/__init__.py` as a Control Surface. The script starts a Python `HTTPServer` on a background thread. Live's Python API may only be called from Live's main thread, so the HTTP handler does not touch Live: it puts each request on a queue and waits. Live calls `update_display()` on the main thread several times a second; that method drains the queue, runs the route, and hands the result back. A request that is not answered within 5 seconds returns `{"error": "timeout"}`.

Repository layout:

```
remote-script/ClaudeBridge/   the folder you install into Live
  ClaudeBridge.py             server, queue, and every route
  lom_resolver.py             path walking for /lom
  freesound_client.py         Freesound search and preview download
  rack_builder.py             rack templates and macros
  session_layouts.py          named arm/select/tempo presets (layouts/*.json)
  plugin_scanner.py           plugin list and Native Instruments preset scan
  push_router.py              Push encoder binding table
  bridge_config.py            optional config.json loader
  config.example.json         example configuration
  midi_mappings.example.json  example MIDI CC mappings
cli/                          the cb command (TypeScript)
skill/ableton-producer/       agent skill
tests/                        unit tests and two integration scripts
scripts/restart_ableton.sh    quit Live, relaunch, wait for the bridge
examples/tones/               two example device snapshots
docs/                         preview image and clip shot list
```

## Install in three steps

1. Copy the script folder into Live's User Library:
   ```bash
   cp -R remote-script/ClaudeBridge ~/Music/Ableton/User\ Library/Remote\ Scripts/
   ```
2. Create your config. The example restricts the server to this machine:
   ```bash
   cd ~/Music/Ableton/User\ Library/Remote\ Scripts/ClaudeBridge
   cp config.example.json config.json
   ```
3. Start (or restart) Live, open Settings, go to Link, Tempo & MIDI, and choose **ClaudeBridge** as a Control Surface. Then check it answers:
   ```bash
   curl -s http://127.0.0.1:8766/status
   ```

Live reads the script only at startup. After any change to the code or to `config.json`, restart Live.

### Configuration

`config.json` sits next to the script (or at the path in the `CLAUDEBRIDGE_CONFIG` environment variable). Every key is optional. A file is used because Live is a GUI application and does not see variables from your shell profile.

| Key | Default when absent | Meaning |
| --- | --- | --- |
| `bind_host` | `127.0.0.1` | Address the server binds to. See Safety. |
| `sample_dirs` | `~/Music/Ableton/User Library/Samples`, `~/Music/Ableton/Factory Packs`, `~/Music`, `~/Documents`, `~/Desktop` | Folders walked once at startup to index audio file names for `/browse_samples`. |
| `data_dir` | `~/.claudebridge` | Where `/installed_plugins` writes `ableton-plugins.md`. |
| `freesound_download_dir` | `~/Music/Samples/Claude Downloads` | Where Freesound previews are saved. |
| `freesound_keychain_service` | `claudebridge.freesound_key` | macOS keychain item that holds your Freesound key. |
| `freesound_keychain_account` | empty | Optional keychain account name to match. |
| `freesound_key_file` | `~/.freesound_key` | Plain-file fallback for the key. |

Two more files are created in the script folder as you use it: `midi_mappings.json` (copy `midi_mappings.example.json` to start from an example) and `tones/` (copy files from `examples/tones/` if you want something to load).

### Freesound key

The two Freesound routes need your own API key from <https://freesound.org/apiv2/apply>. The code looks in two places, in this order:

1. The macOS login keychain, a generic password whose service is `claudebridge.freesound_key`:
   ```bash
   security add-generic-password -s claudebridge.freesound_key -a "$USER" -w
   ```
   (`-w` with no value prompts for the key, so it stays out of your shell history.)
2. The file `~/.freesound_key`, containing only the key. Run `chmod 600 ~/.freesound_key`.

There is no environment variable for the key itself. The key is sent to freesound.org as a `token` query parameter over HTTPS. Downloads are the preview OGG, not the original upload, and every sound has its own Creative Commons licence, returned in the `license` field of each search result. Honouring it is up to you.

## Quick start: five curl calls

Start with an empty Live set.

```bash
BASE=http://127.0.0.1:8766

# 1. Is it there?
curl -s $BASE/status

# 2. Create a MIDI track at index 0
curl -s -X POST $BASE/create_track -d '{"type": "midi", "name": "Keys", "index": 0}'

# 3. Load an instrument onto it (name as shown in Live's browser)
curl -s -X POST $BASE/load_device -d '{"track": 0, "name": "Operator"}'

# 4. Create a one-bar clip in the first slot
curl -s -X POST $BASE/create_clip -d '{"track": 0, "slot": 0, "length": 4.0}'

# 5. Write a C major chord into it
curl -s -X POST $BASE/add_notes -d '{"track": 0, "slot": 0, "notes": [
  {"pitch": 60, "time": 0, "duration": 2, "velocity": 100},
  {"pitch": 64, "time": 0, "duration": 2, "velocity": 100},
  {"pitch": 67, "time": 0, "duration": 2, "velocity": 100}]}'
```

To hear it: `curl -s -X POST $BASE/launch_clip -d '{"track": 0, "slot": 0}'`, and `curl -s -X POST $BASE/stop` to stop.

If 8766 was taken when Live started, the bridge is on the next free port. Find it:

```bash
for p in $(seq 8766 8775); do curl -s --max-time 1 http://127.0.0.1:$p/status && echo " <- port $p"; done
```

## Generic LOM endpoints

Paths are rooted at the song object (`Live.Song.Song`). A path is attribute names joined by dots, with `[n]` to index a collection.

```bash
# Read
curl -s "$BASE/lom?path=tempo"
# {"value": 120.0}
curl -s "$BASE/lom?path=tracks"
# {"value": [{"_type": "MidiTrack", "_index": 0, "name": "Keys"}, ...]}

# Write
curl -s -X POST $BASE/lom -d '{"path": "tracks[0].mixer_device.volume.value", "value": 0.7}'
# {"ok": true}

# Describe an object ("song" when no path is given)
curl -s "$BASE/lom/schema?path=tracks[0]"
# {"type": "MidiTrack", "properties": [{"name": "name", "type": "str", "writable": true}, ...]}
```

What to expect:

- Reads are shallow. A scalar comes back as is; a collection comes back as a list of `{_type, _index, name}` stubs; a single object comes back as `{_type, name}`. Walk deeper by extending the path.
- Writes set a property. The proxy cannot call methods, so `fire()`, `create_clip()` and the like go through the named routes.
- `/lom/schema` lists a fixed set of properties known to be safe to read for songs, tracks, clips and devices. It is not a full introspection, and it marks every listed property `"writable": true` without checking.
- Ableton's own Live Object Model reference is the guide to which paths exist.

## Route list

Generated from the routing code in `ClaudeBridge.py`. Bodies are JSON. The server does not check the HTTP method: a route that needs a body needs a POST, and a route that needs none will run on a GET, including ones that change things (`/play`, `/stop`, `/midi_clear_all`). Every reply is HTTP 200; failures are a JSON object with an `error` key, plus a Python `trace` for unhandled exceptions.

### Transport and session

| Route | Body or query | Does |
| --- | --- | --- |
| GET `/status` | | bpm, time signature, track and return counts, playing |
| GET `/snapshot` | | whole set: tracks, devices with every parameter, clips with MIDI notes, returns, scenes |
| POST `/play`, `/stop` | | start, stop playback |
| POST `/set_tempo` | `bpm` | set tempo |
| POST `/set_time_sig` | `num`, `den` | set time signature |
| GET `/get_meter_levels` | | output meter left, right, peak per track and master, at this instant |

### Tracks

| Route | Body or query | Does |
| --- | --- | --- |
| GET `/tracks` | | index, name, type, mute, solo, arm, volume, pan, device count, colour |
| POST `/create_track` | `type` (`audio` or `midi`), `name`, `index`, `color` | create a track |
| POST `/duplicate_track`, `/delete_track`, `/select_track` | `index` | duplicate, delete, select |
| POST `/set_track` | `index` and any of `name`, `volume`, `pan`, `mute`, `solo`, `arm`, `color`, `monitoring` | change track properties |
| POST `/arm_track` | `index` or `indices`, `arm`, `monitoring` | arm several tracks at once; turns exclusive arm off |
| POST `/debug_arm` | `index` | tries to arm a track and reports why it may not |
| GET `/get_inputs` | | input routing names available to track 0 |
| POST `/set_input` | `track`, `name` | set input routing by name |
| POST `/set_send` | `track`, `send`, `value` | set a send level |
| POST `/create_return` | `name` | add a return track |
| POST `/setup_keyboard_track` | `synth`, `track_name`, `backing_chord`, `slot` | find or create a MIDI track, load a synth, arm it, optionally write a chord clip |

### Scenes

| Route | Body or query | Does |
| --- | --- | --- |
| GET `/scenes` | | index, name, tempo |
| POST `/create_scene` | `index`, `name` | create a scene |
| POST `/set_scene` | `index`, `name`, `tempo` | rename, set scene tempo |
| POST `/select_scene`, `/duplicate_scene` | `index` | select, duplicate |
| POST `/launch_scene` | `scene` | fire a scene |
| POST `/arrange_scenes` | `structure` (list of section names), `track_roles`, `source_scene` | one new scene per section, clips copied from the source scene, some muted by role |

### Clips

| Route | Body or query | Does |
| --- | --- | --- |
| GET `/slots/N` | | clip slots of track N |
| POST `/create_clip` | `track`, `slot`, `length` | empty MIDI clip |
| POST `/add_notes` | `track`, `slot`, `notes` (`pitch`, `time`, `duration`, `velocity`, optional `mute`) | add MIDI notes |
| POST `/clear_clip` | `track`, `slot` | remove all notes, keep the clip |
| POST `/quantize_clip` | `track`, `slot`, `grid` (`bar`, `1/2` to `1/32`), `amount` | quantize |
| POST `/set_clip` | `track`, `slot`, `name`, `color`, `loop_start`, `loop_end` | clip properties |
| POST `/set_clip_pitch` | `track`, `slot`, `coarse`, `fine` | audio: clip transpose; MIDI: shifts every note by `coarse` semitones |
| POST `/duplicate_clip` | `track`, `slot`, `to_slot` | copy a clip to another slot |
| POST `/launch_clip` | `track`, `slot` | fire a clip |
| POST `/load_audio_clip` | `track`, `slot`, `path` | load an audio file from disk into a slot of an audio track, replacing any clip there |
| POST `/load_sample` | `track`, `slot`, `path` | older form of the same, without the audio-track check |

### Devices

| Route | Body or query | Does |
| --- | --- | --- |
| GET `/track/N/devices` | | devices on track N |
| GET `/track/N/params/D` | | parameters of device D on track N: name, value, min, max |
| GET `/inspect_param` | `?track=&device=&param=` | every public attribute of one parameter, as strings |
| POST `/load_device` | `track`, `name` | load a native device or plugin by exact browser name |
| POST `/load_chain` | `track`, `devices` (list of names) | load several devices in order, 600 ms apart |
| POST `/delete_device` | `track`, `device` | delete by index |
| POST `/move_device` | `track`, `from`, `to` | move a device within a track (reported unreliable; see Limits) |
| POST `/set_device_param` | `track`, `device`, `param` (name or index), `value` | set a parameter |
| POST `/select_device` | `track`, `device` | select a device so a controller shows it |
| POST `/looper_control` | `track`, `device`, `action` (`record`, `play`, `overdub`, `stop`, `cycle`, `undo`, `clear`, `state`) | drive a Looper device |
| POST `/auto_mix` | `style` (`studio`, `live_performance`, `intimate`) | clamp track volume, reverb and delay mix, and compressor ratio to preset ceilings; returns the changes |
| GET `/list_rack_templates` | | rack templates present in `templates/` |
| POST `/load_rack_template` | `track`, `template` | load a rack template |
| GET `/get_macros` | `?track=&device=` | macro names and values of a rack |
| POST `/set_macro` | `track`, `device`, `macro`, `value` | set a macro |
| POST `/save_tone` | `name` | write every enabled parameter of every device on every track to `tones/<name>.json` |
| POST `/load_tone` | `name` | apply a saved snapshot, matched by track name and device name |
| GET `/list_tones` | | saved snapshot names |
| POST `/delete_tone` | `name` | delete a snapshot file |

### Browser and files

| Route | Body or query | Does |
| --- | --- | --- |
| GET `/browse` | | names of all native audio effects, instruments and MIDI effects |
| GET `/browse_library` | `?category=&q=` (`drums`, `sounds`, `instruments`, `samples`, `packs`, `audio_effects`, `midi_effects`, `user_library`, `plugins`) | search Live's browser; up to 300 `{name, uri}` |
| POST `/load_library_item` | `track`, `slot`, `uri` | select that track and scene, then load the browser item |
| GET `/browse_samples` | `?q=&bpm=&root=` | search the startup index of audio files on disk, or scan `root` on demand; up to 200 `{path, name, folder}` |
| GET `/installed_plugins` | | plugin names from Live's browser; also writes them to `<data_dir>/ableton-plugins.md` |
| GET `/browse_ni_presets` | `?plugin=&q=` | search Native Instruments preset folders by file name |

### Generic LOM proxy

| Route | Body or query | Does |
| --- | --- | --- |
| GET `/lom` | `?path=` | read a value |
| POST `/lom` | `path`, `value` | set a property |
| GET `/lom/schema` | `?path=` | list known-safe properties of an object |

### Freesound

| Route | Body or query | Does |
| --- | --- | --- |
| GET `/search_freesound` | `?q=&duration_min=&duration_max=&tag=` | up to 15 results: id, name, duration, preview URLs, licence |
| POST `/download_freesound` | `sound_id`, `filename` | download the preview OGG; returns the local path |

### Push

These keep a table of eight encoder bindings and write it to `/tmp/push_bindings.json`. A companion Max for Live device that reads the file is needed to make the encoders do anything, and it is not in this repository.

| Route | Body or query | Does |
| --- | --- | --- |
| POST `/bind_push_encoder` | `encoder` (0 to 7), `track`, `device`, `param`, optional `min`, `max` | bind one encoder to one parameter |
| POST `/push_device` | `track`, `device`, `enc_start`, `param_start`, `count` | bind up to eight parameters of a device |
| POST `/unbind_push_encoder` | `encoder` | unbind one |
| POST `/clear_push_bindings` | | clear all |
| GET `/get_push_bindings` | | current table |

### Layouts

A layout is a JSON file in `layouts/` with a tempo and a list of actions (`arm_track`, `disarm_track`, `select_track`, `mute_track`, `set_volume`) that find tracks by name. Four ship as examples: `writing`, `loop`, `tracking`, `producing`.

| Route | Body or query | Does |
| --- | --- | --- |
| GET `/list_layouts` | | layout names |
| POST `/apply_layout` | `name` | apply a layout |
| POST `/save_layout` | `name` | save the current tempo and armed tracks as a layout |

### MIDI mappings and timed plans

| Route | Body or query | Does |
| --- | --- | --- |
| POST `/midi_map` | `cc`, `channel`, `action` (`param`, `looper_cycle`, `looper_stop`, `looper_undo`, `looper_clear`), `track`, `device`, `param` | map a MIDI CC to a parameter or a Looper action; saved to `midi_mappings.json` |
| POST `/midi_unmap` | `cc`, `channel` | remove a mapping |
| GET `/midi_mappings` | | list mappings |
| POST `/midi_clear_all` | | remove all mappings |
| GET `/midi_debug`, `/sysex_log` | | last 20 MIDI and SysEx messages received, for debugging |
| POST `/start_conductor` | `plan`: list of `{at: seconds, action: route name, ...body}` | run routes at set times on a background timer |
| GET `/conductor_status` | | running, elapsed, next five actions |
| POST `/stop_conductor` | | stop the plan |

## The CLI

`cli/` holds `cb`, a thin Node wrapper (Node 18 or later). It probes `localhost` ports 8766 to 8776 for `/status`, caches the answer in `/tmp/ableton_port`, and prints JSON.

```bash
cd cli
npm install
npm run build
npm link        # puts cb on your PATH
```

```bash
cb get tempo                      # GET /lom?path=tempo, prints the value
cb get "tracks[0].name"
cb set tempo 96                   # POST /lom
cb schema "tracks[0]"             # GET /lom/schema
cb snapshot                       # GET /snapshot
cb call status                    # any named route, GET
cb call set_tempo '{"bpm": 96}'   # any named route, POST
```

Two further commands are a personal research helper rather than part of the bridge: `cb research <query>` runs `yt-dlp` (which you must install yourself) to fetch auto-generated subtitles of YouTube tutorials into `cli/knowledge/research/`, and `cb knowledge list|show` reads them back. Those transcripts are other people's content; the folder is ignored by git and none are included. `cli/knowledge/chains.json` and `grooves.json` are hand-written starting points (device chains with parameter values, drum patterns as note lists) for an agent to read; no `cb` command exposes them yet.

## Using it from an agent

`skill/ableton-producer/SKILL.md` is a skill file in the format used by Claude Code and compatible agents. It contains the route reference, the ordering rules that matter (select a track before loading a device, delete devices in reverse order, check exact parameter names before setting them), device notes, and a few workflows.

1. Copy the folder to where your agent loads skills, for Claude Code `~/.claude/skills/ableton-producer/`.
2. Edit the "User's Setup" section so it describes your instruments, sample folders and taste.
3. Ask for something: "set up a vocal track and a guitar track at 84 bpm".

The skill tells the agent to call `/snapshot` first. An agent with shell access can do anything the API can do, so read Safety before pointing one at a set you care about.

## Safety

- **Bind address.** By default the server binds to `127.0.0.1`, so only the same machine can reach it. Setting `bind_host` to `0.0.0.0` in `config.json` opens it to every network interface: any device that can reach the machine on that port can then control Live, with no authentication. Do that only on a network you trust.
- **Port.** The first free port from 8766 to 8775, chosen when Live loads the script.
- **No authentication, no TLS, no method checks.** Any local process can call it. A web page open in your browser can also send requests to a localhost port, and this server does not check where a request came from.
- **It touches files, not only Live.** `/load_audio_clip` and `/load_sample` load any path given. `/browse_samples?root=` lists audio file names under any folder. `/save_tone`, `/delete_tone` and `/save_layout` build a file name from the `name` you send without sanitising it. `/installed_plugins` and `/download_freesound` write files. At startup the script walks the `sample_dirs` folders and keeps the audio file names in memory.
- **Changes are real.** Routes delete tracks, devices and clips without confirmation. Live's undo usually covers them, but save first.
- **`scripts/restart_ableton.sh` force kills Live** if it does not quit within 15 seconds. Unsaved work is lost.
- **Outbound network.** Only the two Freesound routes make outbound requests, to freesound.org.

## Tests

```bash
pytest tests
```

27 unit tests cover the path resolver, the Freesound client (network mocked), the Native Instruments preset scan and session layouts. They use mocks and need neither Live nor a network. They passed on this export with Python 3.15 and pytest.

Two scripts test against a running Live and were not run when this copy was prepared:

- `tests/test_bridge.sh [PORT]` makes 16 checks on tone memory, sample search, auto mix, scene arrangement and the conductor. It changes the open set, and with no port it restarts Live.
- `tests/test_cb_integration.sh` checks the built `cb` command. It sets the tempo to 93.

## Limits

- Used on one machine: macOS, Ableton Live 12 Suite (12.2), Live's bundled Python 3.11. Other editions, Live 11 and Windows are untested. The keychain lookup and the restart script are macOS only.
- This public copy differs from the copy that was in daily use: machine-specific paths moved into `bridge_config.py` and `config.json`. The unit tests pass and the package imports against stub `Live` modules, but this exact copy has not been loaded in Live.
- Requests run one at a time on Live's display tick. A slow route, or `/snapshot` on a large set, can pass the 5 second limit; the HTTP reply is then a timeout even though the work may still finish.
- Every reply is HTTP 200. Check for an `error` key.
- Loading devices goes through Live's browser and the selected track. Names must match the browser exactly, and a load lands on whatever is selected at that moment.
- `/move_device` exists, but the skill notes record that it did not work in practice.
- `/lom` cannot call methods, and `/lom/schema` covers a fixed list of properties.
- `/load_tone` matches by track name and device name, so renaming a track orphans its saved values.
- `templates/` is empty. The rack template routes expect `vocal-chain.adg`, `guitar-chain.adg` and `drums-basic.adg` there and in your User Library; none are included.
- The Push routes only maintain a bindings file; the Max for Live device that acts on it is not included.
- The SysEx handler in `receive_midi` recognises one message pattern, from one Blackstar amplifier's footswitch, and maps its buttons to CC 20 and up. Other hardware needs its own pattern.
- `/setup_keyboard_track` knows eight chord names (F, C, Dm, Am, Bb, Gm, G, Em).
- `/auto_mix` and `/arrange_scenes` apply fixed rules of thumb, not analysis of the audio.
- The route and skill references describe Live 12 device and parameter names; they change between Live versions.

## Credits and third-party notices

- Ableton Live's Python API (`Live`, `_Framework`) is part of Ableton Live and is not included here. Ableton, Live and Push are trademarks of Ableton AG.
- Claude is a trademark of Anthropic. The name of this project describes what it was built to work with; it is not an Anthropic product.
- [Freesound](https://freesound.org) API, used with your own key under Freesound's terms. Sounds carry their own Creative Commons licences.
- CLI build dependencies, not redistributed here: TypeScript (Apache-2.0) and `@types/node` (MIT). `yt-dlp` is an optional external tool.
- The Python code uses only the standard library.

Licence: to be decided before release.
