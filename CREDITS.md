# 💖 Credits and licenses

Meowdy is **not a fork**, but it is built on other people's work.
All the credit for the original bot goes to its authors.

| Component | Authors | Source | License |
|---|---|---|---|
| The bot (everything except the parts listed below as Meowdy's) | **ChocoMeow** and the Vocard contributors | [ChocoMeow/Vocard](https://github.com/ChocoMeow/Vocard), v2.7.3, commit `9447b0a` | MIT ([`LICENSE`](LICENSE)) |
| `dashboard/` (modified, see below) | **ChocoMeow** and the Vocard-Dashboard contributors | [ChocoMeow/Vocard-Dashboard](https://github.com/ChocoMeow/Vocard-Dashboard), commit `938be0d` | AGPL-3.0 ([`dashboard/LICENSE`](dashboard/LICENSE)) |
| `ExponentialBackoff` in `voicelink/utils.py` | Rapptz | [Rapptz/discord.py](https://github.com/Rapptz/discord.py) | MIT (see the file header) |
| Meowdy's changes (listed below) | xjuanfxx | this repository | MIT |

## What Meowdy changes

- `voicelink/pool.py`, `voicelink/player.py` — node failover, search fallback and playback failover.
- `tests/failover_test.py` — tests for the above with fake Lavalink nodes.
- `start.py` — runs the bot and the dashboard in one server.
- `config_sync.py` — adds new settings from the example files to your `settings.json` files.
- `tests/config_sync_test.py` — tests for the settings sync.
- Bot channel, `/dashboard`, command sync, autoplay, faster searches and leaving when idle
  (`cogs/`, `voicelink/`, `main.py`) with their tests in `tests/`.
- `requirements.txt` — adds the dashboard's dependencies and uses `aiohttp` 3.12.15 for both.
- User-facing text, help menu, default colour and activity rebranded to Meowdy.
- `update.py` — no longer suggests replacing Meowdy with upstream Vocard.
- `dashboard/` — Meowdy theme (`assets/scss/_meowdy.scss`, new palette in `colors.scss`, logo
  `static/img/meowdy.svg`), rebranded header, footer and title, volume slider in steps of 5, and the
  websocket stays connected for 30 minutes in a hidden tab.
- `README.md`, `CREDITS.md`, `assets/banner.svg`. The original README is kept as `README-Vocard.md`.

Every change is in the git history, starting from an unmodified import of Vocard.

## About the dashboard's AGPL-3.0

The dashboard is **modified** by Meowdy. Because it is offered to people over a network, the AGPL
requires offering them the source code of the modified version: this repository is public, and the
dashboard's footer links to it and to the license. If you run a modified copy yourself, keep doing the same.

If you enjoy Meowdy, please support the original author: https://github.com/ChocoMeow/Vocard
