![ClaudeBridge: an annotated terminal example and a diagram of how a request reaches Live](docs/preview.png)

# ClaudeBridge

ClaudeBridge lets Claude, or any script, control Ableton Live. It runs inside Live as a control surface and answers simple web requests: read what is in the set, add a track, load an instrument, write notes, press play.

I built it so I can say what I want in plain words, such as "set up a vocal track and a guitar track at 84 bpm", and watch it happen in the set I have open. Claude does the talking. This is the part that does the work in Live.

The picture above is an illustration with made-up track names, not a recording. ClaudeBridge is not affiliated with Ableton or Anthropic.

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

What you can call:

- **82 routes**, most of them for the common jobs: transport, tracks, scenes, clips, MIDI notes, devices, Live's browser, saved device settings. [docs/ROUTES.md](docs/ROUTES.md) lists them all.
- One of them, **`/lom`**, is general. It reads or sets almost any property in Live by its path, such as `tracks[0].mixer_device.volume.value`.
- **`cb`**, a small command line tool that finds the bridge for you.
- **An agent skill**, a text file that teaches Claude the routes and the order to use them in.

## What you need

- Ableton Live 12. I use Suite 12.2 on a Mac. Nothing else has been tested.
- Node 18 or later, only for the `cb` command.
- The part inside Live uses Python's standard library and nothing else.

## Install

1. Download or clone this repository, then copy the script folder into Live's User Library:
   ```bash
   cp -R remote-script/ClaudeBridge ~/Music/Ableton/User\ Library/Remote\ Scripts/
   ```
2. Start or restart Live. Open Settings, go to Link, Tempo & MIDI, and choose **ClaudeBridge** as a Control Surface.
3. Check that it answers:
   ```bash
   curl -s http://127.0.0.1:8766/status
   ```

Live reads the script only when it starts, so restart Live after changing the code or the settings. If nothing answers, look for `[ClaudeBridge]` in Live's Log.txt. It says which port was used, or why the bridge did not start.

## Try it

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

### With Claude

1. Copy `skill/ableton-producer/` to where your agent loads skills. For Claude Code that is `~/.claude/skills/ableton-producer/`.
2. Edit its "User's Setup" section so it describes your instruments, sample folders and taste.
3. Ask for something.

The skill tells Claude to read the whole set before it changes anything. Read Safety first, and don't point it at a set you can't afford to lose.

## Using it from another computer

By default the bridge only listens to the computer Live runs on, and needs no key. To control Live from a second computer, both sides need the same secret key. Without a key the bridge refuses to start on any address that other computers can reach.

**On the computer that runs Live**, make a key:

```bash
mkdir -p ~/.claudebridge && chmod 700 ~/.claudebridge
(umask 077; openssl rand -hex 32 > ~/.claudebridge/key)
```

Then make `config.json` in the installed `ClaudeBridge` folder and restart Live:

```json
{"bind_host": "0.0.0.0"}
```

`0.0.0.0` means every network this computer is on. It is safer to put one address there, such as the computer's address on a private network like Tailscale. That address has to exist when Live starts.

**On the other computer**, put the same line in `~/.claudebridge/key`, run `chmod 600` on it, and tell `cb` where Live is:

```bash
export CLAUDEBRIDGE_HOST=studio-mac.local
cb get tempo
```

With `curl`, send the key as a header:

```bash
curl -s -H "Authorization: Bearer $(cat ~/.claudebridge/key)" http://studio-mac.local:8766/status
```

Once a key exists, every request needs it, including requests from the computer Live runs on. To change it, replace the file on both computers and restart Live. Both sides also accept the key in a `CLAUDEBRIDGE_KEY` environment variable, but Live does not see variables from your shell profile, so use the file there.

## Safety

- **The key is a password, not encryption.** Requests travel as plain HTTP, so someone who can watch the network can read the key. Use a network you trust, or one that encrypts for you, such as Tailscale or an SSH tunnel. Never open the port to the internet.
- **Without a key, any program on the same computer can use the bridge.** Web pages are refused either way.
- **A caller can do a lot.** It can delete tracks and clips without asking. It can load any audio file by its path, list the audio files in any folder, and write a few files of its own. Live's undo usually covers changes to the set, but save first.
- **`scripts/restart_ableton.sh` force-quits Live** if it has not quit after 15 seconds. Unsaved work is lost.
- **At startup it lists the audio files** in your Music, Documents and Desktop folders so it can search them by name. The list stays in memory. Set `sample_dirs` to change the folders.
- **It only goes online for Freesound**, and only when you call one of the two Freesound routes.

## Settings

All optional. Copy `config.example.json` to `config.json` in the installed folder and keep the lines you need.

| Setting | Default | Meaning |
| --- | --- | --- |
| `bind_host` | `127.0.0.1` | Address to listen on. Anything but this computer needs a key. |
| `key_file` | `~/.claudebridge/key` | File that holds the key. It must be readable only by you. |
| `sample_dirs` | your Music, Documents and Desktop folders, and two Ableton folders | Folders to index for `/browse_samples`. |
| `data_dir` | `~/.claudebridge` | Where `/installed_plugins` saves its list. |
| `freesound_download_dir` | `~/Music/Samples/Claude Downloads` | Where Freesound previews are saved. |
| `freesound_keychain_service`, `freesound_keychain_account` | `claudebridge.freesound_key`, empty | macOS keychain item with your Freesound API key. |
| `freesound_key_file` | `~/.freesound_key` | Used when the keychain has no such item. |

`cb` reads `CLAUDEBRIDGE_HOST`, `CLAUDEBRIDGE_KEY` and `CLAUDEBRIDGE_KEY_FILE` from the environment.

The Freesound routes need your own API key from <https://freesound.org/apiv2/apply>. To keep it in the keychain, run this and paste the key when asked:

```bash
security add-generic-password -s claudebridge.freesound_key -a "$USER" -w
```

Freesound downloads are the preview files. Each sound has its own licence, which the search results show.

## Tests

```bash
pytest tests
```

There are 107 tests. They load the real script, start the real server and send it real requests, with a small stand-in for Live behind it. They cover the key, the refusals, the queue and the routes that have been fixed, and need neither Live nor a network. The three that check `cb` are skipped until it is built.

They cannot show that Live itself behaves like the stand-in. `tests/test_bridge.sh` and `tests/test_cb_integration.sh` check against a running Live. They change the open set, so use an empty one.

## Limits

- **This exact copy has not been run in Live yet.** It is a cleaned-up version of the copy I use, with fixes added since. The fixes most worth checking in Live are `/move_device`, `/load_chain`, the rack macro routes, and MIDI pedals mapped to a Looper.
- `/quantize_clip` may use the wrong grid. Two sources disagree about the numbers Live expects, so check the result by ear.
- `/lom` can read and set properties but cannot call Live's functions. That is what the named routes are for.
- Devices load through Live's browser, so names must match it exactly.
- A saved tone is matched by track and device name. Rename a track and its saved settings no longer apply.
- `/auto_mix` and `/arrange_scenes` follow fixed rules. They do not listen to the audio.
- The rack template routes need three rack files that are not included. The Push routes need a Max for Live device that is not included either.
- The amplifier footswitch support recognises one Blackstar amplifier.

## What is where

```
remote-script/ClaudeBridge/   the folder that goes into Live
  ClaudeBridge.py             server, queue and routes
  access.py                   who may connect: the key and the refusals
  bridge_config.py            settings
  lom_resolver.py             paths for /lom
  the rest                    one file per feature
cli/                          the cb command
skill/ableton-producer/       the agent skill
docs/                         route reference, preview image, plan for a demo clip
examples/tones/               two example saved tones, for the tones/ folder
tests/  scripts/
```

## Licence and credits

No licence has been chosen yet. Until there is one, you may read the code here but have no general permission to reuse it.

Ableton, Live and Push are trademarks of Ableton AG. Claude is a trademark of Anthropic. Ableton's Python API is part of Live and is not included. The `cb` command is built with TypeScript (Apache-2.0) and `@types/node` (MIT).
