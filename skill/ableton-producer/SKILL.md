---
name: ableton-producer
description: Control Ableton Live 12 as a producer via ClaudeBridge HTTP API. Use when the user asks to set up tracks, load effects, load samples, write MIDI, manage scenes, browse the library, save/restore device states, mix, or do anything in Ableton Live.
---

# Ableton Producer Skill

## ClaudeBridge
- HTTP API running inside Ableton as a Remote Script
- Location: `~/Music/Ableton/User Library/Remote Scripts/ClaudeBridge/`
- Port: first free port from 8766 to 8775, chosen at startup
- On its own machine it needs no key. If a request answers 401, this copy has a shared key: use the `cb` command, which reads the key itself, and never print the key or put it in a file, a message or a commit
- Treat every POST as a change to the user's live session
- **Requires full Ableton restart to reload after any code changes**
- Repo scripts: `scripts/restart_ableton.sh` (restart + wait for bridge; force kills Live if it will not quit, so save first), `tests/test_bridge.sh` (integration tests; they change the open set)

### Find active port
```bash
for port in $(seq 8766 8775); do
  result=$(curl -s --max-time 1 http://127.0.0.1:$port/status 2>/dev/null)
  if [ ! -z "$result" ]; then echo "PORT=$port: $result"; break; fi
done
```

### Always start with a snapshot
```bash
curl -s --max-time 15 http://127.0.0.1:$PORT/snapshot
```
Returns the **entire session** in one call: all tracks, every device + all params, all clips (with MIDI notes), all scenes, return tracks, sends. Use this before touching anything so you understand exactly what's there.

---

## Critical Rules
- **Always call `select_track` before `load_device`** — browser loads to currently selected track
- **Always `select_track` + `select_scene` before `load_library_item`** — same reason
- **Never guess device/param names** — use `/track/N/devices` and `/track/N/params/D` or read from snapshot
- **`delete_device` takes index int**, not a device object
- **Delete in reverse index order** — deleting 3 before 2 before 1 before 0
- **`add_notes` uses Live 11+ API** (`add_new_notes`) — no legacy dialog will appear
- **Audio clips**: use `load_audio_clip` (file on disk) or `load_library_item` (Ableton browser), NOT `create_clip`
- **`Dry/Wet` vs `Dry Wet`** — check actual param name with snapshot before setting (Echo uses `Dry Wet`)

---

## Full API Reference

```bash
BASE="http://127.0.0.1:8766"   # or whatever port was found

# ── Session Overview ─────────────────────────────────────────────────────────
curl $BASE/status               # bpm, time_sig, track_count, playing
curl $BASE/snapshot             # FULL session: all tracks/devices/params/clips/scenes

# ── Tracks ───────────────────────────────────────────────────────────────────
curl $BASE/tracks
curl -X POST $BASE/select_track    -d '{"index": N}'
curl -X POST $BASE/set_track       -d '{"index": N, "name": "...", "color": N, "volume": 0.85, "pan": 0.0, "mute": false, "solo": false, "arm": true, "monitoring": 0}'
curl -X POST $BASE/create_track    -d '{"type": "audio"|"midi", "name": "...", "index": N}'
curl -X POST $BASE/duplicate_track -d '{"index": N}'   # clone track, new appears at N+1
curl -X POST $BASE/delete_track    -d '{"index": N}'
curl -X POST $BASE/set_send        -d '{"track": N, "send": N, "value": 0.5}'

# ── Devices ──────────────────────────────────────────────────────────────────
curl $BASE/browse                  # list all native Ableton devices (effects/instruments/midi)
curl $BASE/track/N/devices         # list devices on a track
curl $BASE/track/N/params/D        # list all params for device D on track N
curl -X POST $BASE/select_track    -d '{"index": N}'   # REQUIRED before load_device
curl -X POST $BASE/load_device     -d '{"track": N, "name": "Reverb"}'
curl -X POST $BASE/delete_device   -d '{"track": N, "device": N}'
curl -X POST $BASE/set_device_param -d '{"track": N, "device": N, "param": "Dry/Wet", "value": 0.4}'
curl -X POST $BASE/move_device     -d '{"track": N, "from": N, "to": N}'

# ── Transport ────────────────────────────────────────────────────────────────
curl -X POST $BASE/play
curl -X POST $BASE/stop
curl -X POST $BASE/set_tempo       -d '{"bpm": 120}'
curl -X POST $BASE/set_time_sig    -d '{"num": 4, "den": 4}'

# ── Scenes ───────────────────────────────────────────────────────────────────
curl $BASE/scenes
curl -X POST $BASE/create_scene    -d '{"index": N, "name": "verse"}'
curl -X POST $BASE/select_scene    -d '{"index": N}'
curl -X POST $BASE/set_scene       -d '{"index": N, "name": "...", "tempo": 120}'
curl -X POST $BASE/duplicate_scene -d '{"index": N}'
curl -X POST $BASE/launch_scene    -d '{"scene": N}'

# ── Clips (MIDI) ─────────────────────────────────────────────────────────────
curl $BASE/slots/N                 # list all clip slots on track N
curl -X POST $BASE/create_clip     -d '{"track": N, "slot": N, "length": 4.0}'
curl -X POST $BASE/add_notes       -d '{"track": N, "slot": N, "notes": [{"pitch":60,"time":0,"duration":0.5,"velocity":100}]}'
curl -X POST $BASE/clear_clip      -d '{"track": N, "slot": N}'        # wipe all notes, keep clip
curl -X POST $BASE/quantize_clip   -d '{"track": N, "slot": N, "grid": "1/16", "amount": 1.0}'  # grid: bar|1/2|1/4|1/8|1/16|1/32
curl -X POST $BASE/set_clip        -d '{"track": N, "slot": N, "name": "...", "color": N, "loop_start": 0, "loop_end": 4}'
curl -X POST $BASE/set_clip_pitch  -d '{"track": N, "slot": N, "coarse": 0, "fine": 0.0}'
# AUDIO clips: sets clip.pitch_coarse / clip.pitch_fine natively (coarse -48..48 semitones, fine -50..50 cents)
# MIDI clips: shifts all note pitches by coarse semitones (fine is ignored — Live has no native MIDI transpose)
curl -X POST $BASE/launch_clip     -d '{"track": N, "slot": N}'
curl -X POST $BASE/duplicate_clip  -d '{"track": N, "slot": N, "to_slot": N}'

# ── Clips (Audio) ────────────────────────────────────────────────────────────
# Load a WAV/AIF from disk into an audio track slot:
curl -X POST $BASE/load_audio_clip -d '{"track": N, "slot": N, "path": "/absolute/path/to/file.wav"}'
curl -X POST $BASE/set_clip_pitch  -d '{"track": N, "slot": N, "coarse": -2}'  # audio: native transpose

# Load from Ableton's built-in browser (select track+scene first!):
curl -X POST $BASE/select_track    -d '{"index": N}'
curl -X POST $BASE/select_scene    -d '{"index": N}'
curl -X POST $BASE/load_library_item -d '{"track": N, "slot": N, "uri": "query:Drums#Drum%20Hits:Kick:FileId_76916"}'

# ── Ableton Built-in Library Browser ─────────────────────────────────────────
# Categories: drums | sounds | samples | instruments | packs | audio_effects | midi_effects | user_library | plugins
curl "$BASE/browse_library?category=drums&q=kick"      # search kicks
curl "$BASE/browse_library?category=samples&q=drum+and+bass"  # search loops
curl "$BASE/browse_library?category=sounds&q=bass"     # instrument presets
# Returns: [{name, uri}] — use uri with load_library_item

# ── Sample Scout (file system) ───────────────────────────────────────────────
curl "$BASE/browse_samples?q=kick"                     # search indexed files by name
curl "$BASE/browse_samples?q=snare&bpm=118"            # filter by bpm in filename
curl "$BASE/browse_samples?root=/path/to/folder"       # ad-hoc scan any folder
# Scans the folders in config.json "sample_dirs" (default: ~/Music, ~/Documents, ~/Desktop and two Ableton folders)
# Returns: [{path, name, folder}] — use path with load_audio_clip

# ── Tone Memory (device state snapshots) ─────────────────────────────────────
curl -X POST $BASE/save_tone   -d '{"name": "my_preset"}'   # snapshot ALL device params across all tracks
curl -X POST $BASE/load_tone   -d '{"name": "my_preset"}'   # restore by param name match
curl $BASE/list_tones                                         # list saved tones
curl -X POST $BASE/delete_tone -d '{"name": "my_preset"}'

# ── Looper Control ────────────────────────────────────────────────────────────
# Direct HTTP control of a Looper device (no MIDI mapping needed)
# actions: record | play | overdub | stop | cycle | undo | clear | state
curl -X POST $BASE/looper_control -d '{"track": N, "device": N, "action": "record"}'
curl -X POST $BASE/looper_control -d '{"track": N, "device": N, "action": "state"}'   # returns current state
# State values: stop(0) → record(1) → play(2) → overdub(3)
# cycle: stop→record→play→overdub→play (same as footswitch press)

# ── Meter Levels ─────────────────────────────────────────────────────────────
curl $BASE/get_meter_levels   # snapshot output_meter_left/right for all tracks + master
# Returns: [{index, name, left, right, peak}] — use to check for clipping or silence

# ── Auto Mix ─────────────────────────────────────────────────────────────────
# Styles: studio | live_performance | intimate
# Clamps reverb dry/wet, delay dry/wet, compressor ratio, mixer volume to style targets
curl -X POST $BASE/auto_mix    -d '{"style": "studio"}'
# Returns: {changes: [{track, device, param, old, new}]}

# ── Smart Loop Arrangement ───────────────────────────────────────────────────
# Builds song structure by creating scenes and duplicating clips from source_scene.
# Applies role-based clip muting: vocal muted in verse, guitar in bridge, pad in chorus.
curl -X POST $BASE/arrange_scenes -d '{
  "structure": ["intro","verse","chorus","bridge","chorus","outro"],
  "track_roles": {"0": "drums", "1": "bass", "2": "guitar", "3": "pad"},
  "source_scene": 0
}'

# ── Live Session Conductor ────────────────────────────────────────────────────
# Runs a timed plan of actions in a background thread (0.5s poll resolution).
# action names must match existing route names exactly.
curl -X POST $BASE/start_conductor -d '{
  "plan": [
    {"at": 10, "action": "set_track", "index": 3, "volume": 0.9},
    {"at": 20, "action": "set_device_param", "track": 2, "device": 0, "param": "Dry/Wet", "value": 0.6},
    {"at": 30, "action": "set_tempo", "bpm": 140}
  ]
}'
curl $BASE/conductor_status        # {running, elapsed, upcoming: [next 5 actions]}
curl -X POST $BASE/stop_conductor

# ── MIDI Mappings ─────────────────────────────────────────────────────────────
curl -X POST $BASE/midi_map    -d '{"channel":1,"cc":20,"action":"looper_cycle","track":N,"device":N}'
curl -X POST $BASE/midi_unmap  -d '{"channel":1,"cc":20}'
curl $BASE/midi_mappings
curl -X POST $BASE/midi_clear_all

# ── Push Encoder Bindings (PushRouter) ───────────────────────────────────────
# Requires a companion Max for Live device (not part of this repository) that
# polls /tmp/push_bindings.json. Without it these routes only record bindings.
# Encoders 0-7 map to the Push top row of 8 knobs.

curl $BASE/get_push_bindings
# Returns current encoder→param assignments for all 8 encoders

curl -X POST $BASE/bind_push_encoder -d '{"encoder":0,"track":0,"device":2,"param":3}'
# Bind a single encoder to a specific parameter (optional "min"/"max" override the param range)

curl -X POST $BASE/push_device -d '{"track":0,"device":2,"enc_start":0,"param_start":1,"count":8}'
# Auto-bind up to 8 params from a device; param_start=1 skips Device On/Off (param 0)

curl -X POST $BASE/unbind_push_encoder -d '{"encoder":0}'
curl -X POST $BASE/clear_push_bindings

# Workflow: snapshot → identify track/device indices → push_device or bind_push_encoder
# After binding, always tell the user which 8 params are now on the encoders

# ── Arm / Disarm ──────────────────────────────────────────────────────────────
# Arms one or multiple tracks, disables exclusive arm, sets monitoring
# monitoring: 0=In, 1=Auto, 2=Off
curl -X POST $BASE/arm_track -d '{"index": N, "arm": true, "monitoring": 1}'           # single track
curl -X POST $BASE/arm_track -d '{"indices": [0,1], "arm": true, "monitoring": 1}'     # multiple tracks at once
# Returns: {results: [{index, name, can_be_armed, arm, monitoring}]}
# If arm stays false: go to Ableton Preferences → Audio → Input Config and enable hardware inputs

# ── Arm Diagnostics ───────────────────────────────────────────────────────────
# Debug why a track won't arm — shows before/after, can_be_armed, exclusive_arm, available inputs
curl -X POST $BASE/debug_arm -d '{"index": N}'

# ── Input Routing ────────────────────────────────────────────────────────────
curl $BASE/get_inputs                                         # list available input names
curl -X POST $BASE/set_input   -d '{"track": N, "name": "Input Name"}'

# ── Returns ──────────────────────────────────────────────────────────────────
curl -X POST $BASE/create_return -d '{"name": "Reverb Bus"}'

# ── Freesound Samples ─────────────────────────────────────────────────────────
curl "$BASE/search_freesound?q=indie+drums+loop&duration_max=8&tag=loop"
# Returns: {results: [{id, name, duration, preview_url, license}], count, query}
curl -X POST $BASE/download_freesound -d '{"sound_id": N, "filename": "my-sample"}'
# Returns: {ok, path, filename} — downloads the HQ OGG preview to ~/Music/Samples/Claude Downloads/ (configurable)
# Requires a Freesound API key in the macOS keychain or ~/.freesound_key (see the repository README)

# ── Rack Templates ────────────────────────────────────────────────────────────
curl $BASE/list_rack_templates
# Returns: {templates: [{name, file, path}]} — empty until you add .adg files to the templates/ folder
curl -X POST $BASE/load_rack_template -d '{"track": N, "template": "vocal|guitar|drums"}'
# Loads pre-made .adg rack with named macros — appears on Push 8 top encoders
curl "$BASE/get_macros?track=N&device=N"
# Returns: {macros: [{index, name, value, min, max}], track, device}
curl -X POST $BASE/set_macro -d '{"track": N, "device": N, "macro": 0, "value": 64}'
# macro is the index from get_macros; value must be between that macro's min and max
curl -X POST $BASE/select_device -d '{"track": N, "device": N}'
# Selects device so Push Device view shows it with macro encoders

# ── Plugin Discovery ──────────────────────────────────────────────────────────
curl $BASE/installed_plugins
# Scans Ableton browser plugins, writes inventory to ~/.claudebridge/ableton-plugins.md (config key data_dir)
# Returns: {plugins: [...], count, saved_to}
curl "$BASE/browse_ni_presets?plugin=Massive&q=bass"
# Searches NI preset dirs for plugin presets by name; plugin default: "Massive"
# Returns: {plugin, query, presets: [{name, path}], count}

# ── Session Layouts ───────────────────────────────────────────────────────────
curl $BASE/list_layouts
# Returns: {layouts: ["writing", "loop", "tracking", "producing"]}
curl -X POST $BASE/apply_layout -d '{"name": "writing"}'
# Applies named layout — arms/disarms tracks, sets tempo, selects tracks
# Built-in: writing (guitar+MIDI, 80bpm), loop (guitar, 90bpm), tracking (guitar+vocal), producing (drums+MIDI, 95bpm)
curl -X POST $BASE/save_layout -d '{"name": "my-layout"}'
# Snapshots current armed tracks as a named layout

# ── MIDI Keyboard Track ───────────────────────────────────────────────────────
curl -X POST $BASE/setup_keyboard_track -d '{"synth": "Operator", "track_name": "Keys", "backing_chord": "F C Dm Bb", "slot": 0}'
# Creates/finds MIDI track, loads synth, arms it. Optional backing_chord drops chord clip.
# Supported chords: F C Dm Am Bb Gm G Em (F major defaults)
# backing_chord is space-separated: "F C Dm Bb" = 4 chords, 2 beats each
```

---

## Available Native Devices (Live 12.2.5 Suite)

**Audio Effects:** Align Delay, Amp, Audio Effect Rack, Auto Filter, Auto Pan, Auto Shift, Beat Repeat, Cabinet, Channel EQ, Chorus-Ensemble, Compressor, Corpus, Delay, Drum Buss, Dynamic Tube, Echo, Envelope Follower, EQ Eight, EQ Three, Erosion, External Audio Effect, Filter Delay, Gate, Glue Compressor, Grain Delay, Hybrid Reverb, LFO, Limiter, Looper, Multiband Dynamics, Overdrive, Pedal, Phaser-Flanger, Redux, Resonators, Reverb, Roar, Saturator, Shaper, Shifter, Spectral Resonator, Spectral Time, Spectrum, Tuner, Utility, Vector Delay, Vector Map, Vinyl Distortion, Vocoder

**Instruments:** Analog, Collision, Drift, Drum Rack, Drum Sampler, DS Clang, DS Clap, DS Cymbal, DS FM, DS HH, DS Kick, DS Snare, DS Tom, Electric, Emit, External Instrument, Impulse, Instrument Rack, Meld, Operator, Sampler, Simpler, Tension, Tree Tone, Vector FM, Vector Grain, Wavetable

**MIDI Effects:** Arpeggiator, Bouncy Notes, CC Control, Chord, Envelope MIDI, Expression Control, MIDI Effect Rack, MIDI Monitor, MPE Control, Note Echo, Note Length, Pitch, Random, Scale, Shaper MIDI, Velocity

---

## Auto Shift (Pitch Correction / Autotune)
- `Quantizer Active` — 1.0 = on
- `Quantizer Root` — 0=C, 1=C#, 2=D, 3=Eb, 4=E, 5=F, 6=F#, 7=G, 8=Ab, 9=A, 10=Bb, 11=B
- `Quantizer Internal Scale` — 0=Chromatic, 1=Major **(always set explicitly)**
- `Quantizer Amount` — 1.0 = full correction, 0.5 = subtle
- `Quantizer Smooth` — 1.0 = natural glide, 0.0 = hard T-Pain snap
- `Formant Follow` — 1.0 = preserves vocal character

---

## User's Setup (edit this section for your own studio)
The agent works much better when it knows the room. Replace these example lines with your own.
- Instruments and tuning: e.g. acoustic guitar in standard tuning, one vocal mic
- Controllers: e.g. Push 3, a MIDI footswitch
- Sample folders: e.g. `~/Music/Samples/`
- Genre and references: e.g. folk, lo-fi
- Mix preference: e.g. intimate and warm; default `auto_mix` style "intimate"
- Tempo habits: e.g. 60–100 bpm unless the song says otherwise
- Ableton built-in loops: search `/browse_library?category=samples&q=<style>`

## Common Signal Chains
**Vocals:** EQ Eight → Compressor → Auto Shift → Hybrid Reverb
**Guitar:** EQ Eight → Compressor → Chorus-Ensemble → Pedal → Echo → Tuner

## Quick Setup Workflows

### Start-a-Session Ritual (say "new session" or "let's work on a song")
1. Ask the user to save the new Live set where they keep their sessions, then build the tracks:
2. Create audio track "Vocals" → select it → load EQ Eight → Compressor → Auto Shift → Hybrid Reverb (in order)
   Set Auto Shift: Quantizer Root to the song key, Quantizer Internal Scale=1, Quantizer Amount=0.8, Quantizer Smooth=0.8, Formant Follow=1.0
3. Create audio track "Guitar" → select it → load EQ Eight → Compressor → Chorus-Ensemble → Pedal → Echo → Tuner (in order)
4. Arm both tracks, set monitoring=1 (auto) on each
5. Set tempo (ask user or default 80 bpm)
6. Call `save_tone` with the session name
7. Tell user: "Ready. Hit record whenever."

### Rebuild Vocal Chain on a track
Load in this exact order (select_track first each time):
`EQ Eight` → `Compressor` → `Auto Shift` → `Hybrid Reverb`
Then set Auto Shift: `Quantizer Root`=song key (5 = F), `Quantizer Internal Scale`=1, `Quantizer Amount`=0.8, `Quantizer Smooth`=0.8, `Formant Follow`=1.0

### Rebuild Guitar Chain on a track
Load in this exact order:
`EQ Eight` → `Compressor` → `Chorus-Ensemble` → `Pedal` → `Echo` → `Tuner`

### Looper Performance Setup
1. Find Looper device index from snapshot
2. Use `looper_control` to command it: record → play → overdub → play → stop → clear
3. Map footswitch CC to `looper_cycle` via `midi_map` for hands-free control

---

## Key / MIDI Intelligence (worked example: F major)

Record the user's usual key and tuning in "User's Setup" and build a table like this one for it.

**F major scale MIDI pitches (for backing/MIDI generation):**
F=65, G=67, A=69, Bb=70, C=72, D=74, E=76

**Common chord voicings in F major (root position, MIDI pitches):**
- F major:  [65, 69, 72]  (F A C)
- Bb major: [70, 74, 77]  (Bb D F)
- C major:  [72, 76, 79]  (C E G)
- Dm:       [62, 65, 69]  (D F A)
- Am:       [69, 72, 76]  (A C E)
- Gm:       [67, 70, 74]  (G Bb D)

**Common progressions in F major:**
- I-IV-V:     F → Bb → C (65/70/72)
- I-V-vi-IV:  F → C → Dm → Bb
- I-vi-IV-V:  F → Dm → Bb → C

`setup_keyboard_track` only knows these chord names: F C Dm Am Bb Gm G Em. Anything else becomes a C major triad.

---

## Key Gotchas
- **Arming tracks:** requires hardware inputs enabled in Ableton → Preferences → Audio → Input Config. If arm stays false after `arm_track`, use `debug_arm` to diagnose — check `available_inputs` list.
- No built-in autotune — Auto Shift IS the autotune, must set Internal Scale explicitly or it stays chromatic
- Echo param is `Dry Wet` not `Dry/Wet`
- `move_device` was fixed but not yet tried in Live. If it fails, delete the devices and reload them in the right order
- Ableton factory samples are not raw files on disk — use `/browse_library` not `/browse_samples` for built-ins
- `ClipSlot.create_audio_clip(path)` is the Live 12 API — `load_sample` no longer exists on ClipSlot
- Conductor action names must match route names exactly (e.g. `set_track`, `set_device_param`, `set_tempo`)
- `set_input` exists and works — use `get_inputs` first to see available input names
- `get_meter_levels` is a snapshot, not a stream — call it while playing to see live levels
