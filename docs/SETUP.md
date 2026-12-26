# Settings and remote use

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
