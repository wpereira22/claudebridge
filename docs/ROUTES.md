# Route reference

Examples assume `BASE=http://127.0.0.1:8766`. If your bridge has a key, add `-H "Authorization: Bearer $(cat ~/.claudebridge/key)"` to each `curl`, or use `cb call`, which sends it for you.

## Named routes

There are 82. This list was checked against the routing code in `ClaudeBridge.py`.

- Bodies are JSON objects.
- The server does not check the HTTP method. A route that needs a body needs a POST. A route that needs none also runs on a GET, including ones that change things (`/play`, `/stop`, `/midi_clear_all`).
- Once a request is let in, the reply is HTTP 200 even when the route fails. A failure is a JSON object with an `error` key, plus a Python `trace` for unhandled exceptions. So check for `error`.
- Other status codes mean the request never reached a route: 400 for a body that is not a JSON object, 401 for a missing or wrong key, 403 for a request from a web page or an unknown host name, 413 for a body over 10 MB.
- Names you send for tones, layouts and downloads must be plain file names, without slashes.
- `monitoring` is Live's own number: 0 is In, 1 is Auto, 2 is Off.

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
| POST `/setup_keyboard_track` | `synth`, `track_name`, `backing_chord`, `slot` | find or create a MIDI track, load a synth, arm it with monitoring In, optionally write a chord clip |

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
| POST `/load_chain` | `track`, `devices` (list of names) | load several devices in order, about 600 ms apart; replies at once, and a name that is not found is skipped and noted in Live's Log.txt |
| POST `/delete_device` | `track`, `device` | delete by index |
| POST `/move_device` | `track`, `from`, `to` | move a device to another position on the same track |
| POST `/set_device_param` | `track`, `device`, `param` (name or index), `value` | set a parameter |
| POST `/select_device` | `track`, `device` | select a device so a controller shows it |
| POST `/looper_control` | `track`, `device`, `action` (`record`, `play`, `overdub`, `stop`, `cycle`, `undo`, `clear`, `state`) | drive a Looper device |
| POST `/auto_mix` | `style` (`studio`, `live_performance`, `intimate`) | clamp track volume, reverb and delay mix, and compressor ratio to preset ceilings; returns the changes |
| GET `/list_rack_templates` | | rack templates present in `templates/` |
| POST `/load_rack_template` | `track`, `template` | load a rack template |
| GET `/get_macros` | `?track=&device=` | macro names, values and ranges of a rack |
| POST `/set_macro` | `track`, `device`, `macro`, `value` | set a macro, by its index from `/get_macros` |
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

## Generic LOM endpoints

Paths are rooted at the song object (`Live.Song.Song`). A path is attribute names joined by dots, with `[n]` to index a collection.

```bash
# Read
curl -s "$BASE/lom?path=tempo"
# {"value": 120.0}
curl -s "$BASE/lom?path=tracks"
# {"value": [{"_type": "Track", "_index": 0, "name": "Keys"}, ...]}

# Write
curl -s -X POST $BASE/lom -d '{"path": "tracks[0].mixer_device.volume.value", "value": 0.7}'
# {"ok": true}

# Describe an object ("song" when no path is given)
curl -s "$BASE/lom/schema?path=tracks[0]"
# {"type": "Track", "properties": [{"name": "name", "type": "str", "writable": true}, ...]}
```

What to expect:

- Reads are shallow. A scalar comes back as is; a collection comes back as a list of `{_type, _index, name}` stubs; a single object comes back as `{_type, name}`. Walk deeper by extending the path.
- Writes set a property. The proxy cannot call methods, so `fire()`, `create_clip()` and the like go through the named routes.
- Names that start with an underscore are refused, so a path cannot leave Live's objects for Python's own.
- `/lom/schema` lists a fixed set of properties known to be safe to read for songs, tracks, clips and devices. It is not a full introspection, and it marks every listed property `"writable": true` without checking.
- Ableton's own Live Object Model reference is the guide to which paths exist.
