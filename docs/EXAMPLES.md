# Examples

Start with an empty Live set.

```bash
BASE=http://127.0.0.1:8766

# Create a MIDI track at the front
curl -s -X POST $BASE/create_track -d '{"type": "midi", "name": "Keys", "index": 0}'

# Load an instrument onto it, by its name in Live's browser
curl -s -X POST $BASE/load_device -d '{"track": 0, "name": "Operator"}'

# Make a one-bar clip and write a C major chord into it
curl -s -X POST $BASE/create_clip -d '{"track": 0, "slot": 0, "length": 4.0}'
curl -s -X POST $BASE/add_notes -d '{"track": 0, "slot": 0, "notes": [
  {"pitch": 60, "time": 0, "duration": 2, "velocity": 100},
  {"pitch": 64, "time": 0, "duration": 2, "velocity": 100},
  {"pitch": 67, "time": 0, "duration": 2, "velocity": 100}]}'

# Play it, then stop
curl -s -X POST $BASE/launch_clip -d '{"track": 0, "slot": 0}'
curl -s -X POST $BASE/stop
```

The bridge takes the first free port from 8766 to 8775, so if 8766 is busy, try the next one. `cb` does this for you.

### The cb command

```bash
cd cli
npm install
npm run build
npm link        # puts cb on your PATH

cb get tempo
cb set tempo 96
cb get "tracks[0].name"
cb schema "tracks[0]"             # properties you can read
cb snapshot                       # the whole set as JSON
cb call set_tempo '{"bpm": 96}'   # any named route
```

It exits with an error code when the bridge reports an error, so it works in scripts.

There are two more commands that have nothing to do with Live. `cb research <query>` uses `yt-dlp`, which you install yourself, to save the automatic subtitles of YouTube tutorials into a local folder that git ignores. `cb knowledge list` and `cb knowledge show <query>` read them back. Those subtitles belong to the people who made the videos.
