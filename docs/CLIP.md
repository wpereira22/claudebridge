# Screen recording shot list (30 to 45 seconds)

The preview image in this folder is a diagram. A real clip needs a person at the machine with Live open. This is the plan for it.

## Before recording

- New empty Live set, Session View, default theme. No project name, file path or other window visible.
- A terminal beside Live, large font (18 pt or more), prompt shortened to `$`, working directory somewhere neutral such as `/tmp`. Clear the scrollback.
- Layout: Live on the left two thirds, terminal on the right third. Record at 1920x1080, 30 fps, no microphone. System audio is optional.
- Hide the menu bar clock and status icons, the Dock and notifications (Do Not Disturb on).
- Use only generic track names: Drums, Bass, Keys.
- Run `export BASE=http://127.0.0.1:8766` before recording so each command fits on one line.
- Rehearse once. Type or paste each command, then pause about a second so the change in Live is visible.

## Shots

| Time | Terminal | What the viewer sees in Live |
| --- | --- | --- |
| 0 to 4 s | `curl -s $BASE/status` | Nothing moves. JSON with bpm and track count appears: the bridge is alive. |
| 4 to 10 s | `curl -s -X POST $BASE/create_track -d '{"type":"midi","name":"Keys","index":0}'` | A MIDI track named Keys appears. |
| 10 to 16 s | `curl -s -X POST $BASE/load_device -d '{"track":0,"name":"Operator"}'` | Operator loads in the device view. |
| 16 to 22 s | `curl -s -X POST $BASE/create_clip -d '{"track":0,"slot":0,"length":4}'` | An empty clip appears in the first slot. |
| 22 to 30 s | `curl -s -X POST $BASE/add_notes -d @chord.json` | Double-click the clip first so the piano roll is open: the notes appear. |
| 30 to 36 s | `curl -s -X POST $BASE/launch_clip -d '{"track":0,"slot":0}'` | The clip plays, the meter moves. |
| 36 to 42 s | `cb set tempo 96` then `cb get tempo` | The tempo field changes to 96; the terminal prints `96`. |
| 42 to 45 s | `curl -s -X POST $BASE/stop` | Playback stops. Hold the final frame for a second. |

`chord.json` for the fifth shot, created beforehand in the working directory:

```json
{"track": 0, "slot": 0, "notes": [
  {"pitch": 60, "time": 0, "duration": 2, "velocity": 100},
  {"pitch": 64, "time": 0, "duration": 2, "velocity": 100},
  {"pitch": 67, "time": 0, "duration": 2, "velocity": 100}]}
```

## Optional second take: an agent driving it

Same layout, with a coding agent in the terminal and the skill installed. One prompt, for example "Create a drum track and a bass track at 90 bpm and write a simple two-bar groove." Record the first 30 seconds of tracks, devices and clips appearing. Check the agent's output shows no file paths or account names before using it.

## Before publishing the clip

- Watch it once at full size for anything personal: user name in a prompt or path, project names in Live's title bar, plugin lists, notifications.
- Export as `docs/demo.gif` (about 800 px wide, under 5 MB) or `docs/demo.mp4`, and put it above the diagram in the README.
