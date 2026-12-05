<p align="center">
  <img src="assets/banner.svg" alt="Meowdy — a cozy Discord music bot that keeps the music going" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.11%2B-cba6f7?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/discord.py-2.7-f5c2e7?style=for-the-badge&logo=discord&logoColor=white" alt="discord.py 2.7">
  <img src="https://img.shields.io/badge/Lavalink-v4-f38ba8?style=for-the-badge" alt="Lavalink v4">
  <img src="https://img.shields.io/badge/license-MIT-a6e3a1?style=for-the-badge" alt="MIT license">
</p>

<p align="center">
  <b>Meowdy</b> is a cozy music bot for Discord, built on top of
  <a href="https://github.com/ChocoMeow/Vocard">Vocard</a> by ChocoMeow and tuned for
  <b>free Lavalink nodes</b> and <b>tiny hosts</b> (think a 256 MB Pterodactyl server). 🐾
</p>

---

## 😺 Why Meowdy?

Free Lavalink nodes go down all the time, and YouTube breaks on some of them while it works on others.
Vocard waits for the broken node to come back; **Meowdy just hops to another one**.

| | Vocard | Meowdy |
|---|:---:|:---:|
| Node dies while playing | ⏸️ music stops until *that* node returns | 🐈 moves to another node, same song, same second |
| Node is down when the bot starts | ❌ ignored until restart | 🔁 retried in the background |
| Wait between reconnection attempts | up to ~2 hours | at most 60 s |
| A node can't search (e.g. YouTube blocked) | ❌ error | 🔎 tries the next node |
| A node can't play a track | ⏭️ song skipped | 🎵 retried on another node |
| Every node is down | ⏳ players wait, retries can take hours | 😴 players wait, retried every ≤ 60 s |
| Dashboard on the same server | separate setup | 🧶 one `start.py` runs both |

Everything else is the Vocard you know: slash and prefix commands, playlists, lyrics, filters,
many languages, YouTube, SoundCloud, Spotify, Twitch and more.

## 🐾 Features

- **Node failover**: players move between Lavalink nodes keeping track, position, volume, filters and pause.
- **Search fallback**: a search only fails when *every* node failed.
- **Playback failover**: a track that fails on one node is retried once on each other node, never in a loop.
- **Self-healing nodes**: dead or offline nodes keep reconnecting on their own; connections time out after 15 s.
- **Built-in dashboard**: [Vocard-Dashboard](https://github.com/ChocoMeow/Vocard-Dashboard) bundled in `dashboard/`.
- **Tiny-host friendly**: bot + dashboard idle at ~155 MB of RAM.
- **Safe updates**: new settings are added to your `settings.json` automatically (your values stay),
  and `update.py` won't silently replace Meowdy with upstream Vocard.

## 🚀 Quick start (Pterodactyl / any Python 3.11+ host)

### Pterodactyl with auto-update (recommended)

Set these in the server's **Startup** tab:

| Variable | Value |
|---|---|
| Git Repo Address | `https://github.com/xjuanfxx/Meowdy` |
| Git Branch | `main` |
| Auto Update | **on** (pulls the latest Meowdy on every start) |
| App Py File | `start.py` |
| Requirements File | `requirements.txt` |
| User Uploaded Files | off |

The panel only clones the repo into an **empty** server. If the server already has files
(e.g. an old Vocard), download your `settings.json` from the **File Manager** first, delete
every file, run **Settings → Reinstall Server**, and upload your `settings.json` again.

**Panel doesn't clone at all?** Upload only [`bootstrap.py`](bootstrap.py) (plus your
`settings.json`), set **App Py File** to `bootstrap.py` and start the server. On every start it
downloads Meowdy if it's missing (or replaces an old Vocard), installs the requirements the
first time, and runs `start.py`. Your `settings.json` files are kept.

Then add **several** Lavalink v4 nodes to `settings.json` (see below) and start the server. That's it! 🎉

> 🐾 Your `settings.json` is never overwritten by updates. On every start, `start.py` adds any
> **new** setting from `settings Example.json` with its default value, keeps all of yours as
> they are, and saves the previous file as `settings.json.backup`. The same happens for
> `dashboard/settings.json`. Don't edit the files that come from the repo (only your
> `settings.json` files), or the panel's `git pull` can fail.

### Any other host

```bash
pip install -r requirements.txt
```

```bash
python start.py
```

The first start creates `settings.json` from the example: fill in your token, client ID and
MongoDB URL, then start it again.

### 🧶 Lavalink nodes

Give every node its own key and `identifier`. The more nodes, the less downtime:

```json
"nodes": {
    "CAT-1": {
        "host": "lavalink.example.com",
        "port": 443,
        "password": "youshallnotpass",
        "secure": true,
        "identifier": "CAT-1"
    },
    "CAT-2": {
        "host": "another-node.example.net",
        "port": 2333,
        "password": "youshallnotpass",
        "secure": false,
        "identifier": "CAT-2"
    }
}
```

> 💡 Mix nodes from different providers: YouTube often blocks whole hosting ranges at once.

### 🖥️ Dashboard (optional)

It only starts once `dashboard/settings.json` exists; until then `start.py` runs just the bot.

1. Find your server's **IP:port** in the panel's **Network** tab.
2. In the [Discord Developer Portal](https://discord.com/developers/applications) → **OAuth2**, copy the
   **Client Secret** and add the redirect `http://YOUR_IP:YOUR_PORT/callback`.
3. Copy `dashboard/settings Example.json` to `dashboard/settings.json` and set:

   | Key | Value |
   |---|---|
   | `host` | `"0.0.0.0"` |
   | `port` | your panel port |
   | `password` | any password you make up |
   | `client_id` / `client_secret_id` | your bot's client ID and secret |
   | `secret_key` | a long random string |
   | `redirect_url` | `http://YOUR_IP:YOUR_PORT/callback` |

4. In the bot's `settings.json`, set `ipc_client` to `host: "127.0.0.1"`, the same `port` and
   `password`, and `enable: true`.

> ⚠️ Never commit `settings.json` or `.env`: they hold your secrets (both are git-ignored).

## 🧪 Tests

The failover logic is tested against fake Lavalink nodes that are switched on and off,
and the settings sync against an old `settings.json`:

```bash
python tests/failover_test.py .
```

```bash
python tests/config_sync_test.py .
```

## 🔄 Updating

With **Auto Update** on, Meowdy updates itself on every restart. Otherwise pull the latest
Meowdy from this repository. **Don't run `update.py -l`**: it downloads the
original Vocard and would remove Meowdy's changes (it now refuses unless you pass `--force`).

## 💖 Credits

Meowdy stands on the shoulders of **[Vocard](https://github.com/ChocoMeow/Vocard)** and
**[Vocard-Dashboard](https://github.com/ChocoMeow/Vocard-Dashboard)** by **ChocoMeow** and their
contributors. All the credit for the original bot goes to them. If you like Meowdy, please
consider supporting Vocard too. Full details in [`CREDITS.md`](CREDITS.md); the original Vocard
README is kept in [`README-Vocard.md`](README-Vocard.md).

## 📜 License

The bot is released under the [MIT License](LICENSE). The bundled dashboard keeps its own
[AGPL-3.0 license](dashboard/LICENSE).

<p align="center"><sub>Made with 💜 and a lot of meows.</sub></p>
