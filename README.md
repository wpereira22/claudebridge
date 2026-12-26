# ClaudeBridge

ClaudeBridge lets Claude, or any script, control Ableton Live. It runs inside Live as a control surface and answers simple web requests: read the set, add a track, load an instrument, write notes, press play.

![A terminal running cb commands: reading and setting the tempo, renaming a track, and asking for the status](docs/screenshot.png)

*Real output from the `cb` command, talking to the small stand-in for Live that the tests use. It was not taken in Live, and the tracks are made up.*

I built it so I can say what I want in plain words, such as "set up a vocal track and a guitar track at 84 bpm", and watch it happen in the set I have open. Claude does the talking. This is the part that does the work.

## How it works

```mermaid
flowchart LR
  A["Claude, a script,<br/>curl or the cb command"] -- "HTTP + JSON<br/>(plus a key, from another computer)" --> B
  subgraph Live["Ableton Live"]
    B["Web server<br/>on its own thread"] -- "queue" --> C["Live's main thread"]
    C --> D["Tracks, clips, devices,<br/>scenes, browser"]
  end
```

Live only allows its Python API to be used from its main thread. So the web server never touches Live itself. It puts each request on a queue, Live picks it up on its next display update, and the answer goes back to the caller. If Live is busy for more than 5 seconds, for example because a dialog is open, the caller gets a timeout and the waiting request is dropped instead of running later.

- **82 routes** for the common jobs: transport, tracks, scenes, clips, notes, devices and Live's browser. [docs/ROUTES.md](docs/ROUTES.md) lists them.
- **`/lom`** reads or sets almost any property in Live by its path, such as `tracks[0].mixer_device.volume.value`.
- **`cb`**, a small command line tool that finds the bridge for you.
- **An agent skill**, a text file that teaches Claude the routes.

## What isn't finished

- **This exact copy has not been run in Live.** It is a cleaned-up version of the one I use, with fixes added since. Check `/move_device`, `/load_chain`, the rack macro routes and MIDI pedals mapped to a Looper first.
- Only Live 12.2 Suite on a Mac has been used, and only with my own copy.
- `/quantize_clip` may use the wrong grid. Check the result by ear.
- `/lom` can't call Live's functions, only read and set properties.
- `/auto_mix` and `/arrange_scenes` follow fixed rules. They don't listen to the audio.
- The rack template and Push routes need files that aren't included. Footswitch support knows one Blackstar amplifier.

## Install

You need Ableton Live 12, and Node 18 or later for `cb`. The part inside Live needs nothing else.

1. Copy the script into Live's User Library:
   ```bash
   cp -R remote-script/ClaudeBridge ~/Music/Ableton/User\ Library/Remote\ Scripts/
   ```
2. Restart Live. In Settings, under Link, Tempo & MIDI, choose **ClaudeBridge** as a Control Surface.
3. Check that it answers:
   ```bash
   curl -s http://127.0.0.1:8766/status
   ```
4. Build `cb`:
   ```bash
   cd cli && npm install && npm run build && npm link
   cb get tempo
   ```

If nothing answers, look for `[ClaudeBridge]` in Live's Log.txt.

To use it with Claude Code, copy `skill/ableton-producer/` to `~/.claude/skills/` and edit its "User's Setup" section.

More: [examples](docs/EXAMPLES.md), and [settings and using it from another computer](docs/SETUP.md).

## Safety

- **The key is a password, not encryption.** Requests travel as plain HTTP, so someone who can watch the network can read the key. Use a network you trust, or one that encrypts for you, such as Tailscale or an SSH tunnel. Never open the port to the internet.
- **Without a key, any program on the same computer can use the bridge.** Web pages are refused either way.
- **A caller can do a lot.** It can delete tracks and clips without asking. It can load any audio file by its path, list the audio files in any folder, and write a few files of its own. Live's undo usually covers changes to the set, but save first.
- **`scripts/restart_ableton.sh` force-quits Live** if it has not quit after 15 seconds. Unsaved work is lost.
- **At startup it lists the audio files** in your Music, Documents and Desktop folders so it can search them by name. The list stays in memory. Set `sample_dirs` to change the folders.
- **It only goes online for Freesound**, and only when you call one of the two Freesound routes.

## Tests

```bash
pytest tests
```

107 tests load the real script, start the real server and send it real requests, with a stand-in for Live behind it. They use their own ports, so they can't reach a Live that is open. The three that check `cb` are skipped until it is built. They can't show that Live itself behaves like the stand-in.

`tests/test_bridge.sh` and `tests/test_cb_integration.sh` are different: they change the set that is open in Live. Use an empty one.

## Licence and credits

[MIT](LICENSE). Ableton, Live and Push are trademarks of Ableton AG, and Claude is a trademark of Anthropic. This project is not affiliated with either. Live's Python API is part of Live and is not included.
