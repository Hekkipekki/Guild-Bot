# Guild Bot

Modern Discord raid management bot built for World of Warcraft guilds.

Guild Bot focuses on:
- Raid signups
- Raid compositions
- Attendance tracking
- Recurring raids
- Reminders
- Raid addon links
- Persistent interactive Discord UI

---

# Features

## Raid Signups
- Class/spec signup system
- Tank / Healer / DPS role tracking
- Bench / Late / Tentative / Absence statuses
- Persistent signup embeds
- Character saving per user

## Raid Builder
- Interactive `/raid` setup flow
- Title / description / leader editing
- Raid templates
- Recurring raids
- Automatic repost lifecycle

## Raid Composition
- Drag-style raid composition builder
- Group 1 / Group 2 / Bench support
- Attendance snapshot integration

## Attendance System
- Attendance reports based on posted raid compositions
- Automatic attendance snapshots from comps
- Attendance editing tools
- Visual attendance heatmap generation

## Raid Resources
- Persistent addon links with per-server visibility settings

## Multi Guild Support
- Per-guild configuration
- Separate raid teams/admins
- Separate raid resource panels

---

# Tech Stack

- Python
- discord.py
- Pillow
- Matplotlib
- JSON persistence

---

# Installation

## Clone Repository

```bash
git clone https://github.com/Hekkipekki/Guild-Bot.git
cd Guild-Bot
```

## Install Dependencies

```bash
pip install -r requirements.txt
```

## Create secrets_local.py

```python
TOKEN = "YOUR_DISCORD_BOT_TOKEN"

DEV_MODE = True or False

TEST_GUILD_ID = None or 'Server id'
```

## Start Bot

```bash
py bot.py
or click Start Bot.bat
```

---

# Development Setup

Recommended workflow:

```txt
Local Dev Bot
↓
GitHub
↓
PebbleHost Live Bot
```

## Local Development
- Separate DEV Discord bot
- Separate test server
- Unicode fallback emojis
- Guild-only command sync

## Live Deployment
- Hosted on PebbleHost
- Uses production Discord bot
- Uses application emojis
- Global command sync

---

# PebbleHost Deployment

1. Merge tested changes into `main` in [Hekkipekki/Guild-Bot](https://github.com/Hekkipekki/Guild-Bot).
2. In PebbleHost Git Management, use the repository HTTPS URL and the `main` branch. Set the Bot Start File to `bot.py`.
3. Restart the server to deploy. Check the console for a successful Git update and the production bot login. The checked-out revision is shown in `.git/HEAD` or the branch it references.

If checkout stops because an untracked file would be overwritten, move the listed conflicting file out of the checkout before restarting. Keep a backup of `data/guilds/` and `secrets_local.py` when transferring or reinstalling the service. They are host-local files excluded from Git. The JSON files directly under `data/` are legacy snapshots. Current raid data is stored per Discord server in `data/guilds/`.

---

# Commands

## Raid Commands

| Command | Description |
|---|---|
| `/raid` | Create raid signup |
| `/attendance` | Generate attendance report |
| `/setup` | Configure guild settings |

---

# Project Structure

```txt
cogs/       -> Slash commands & schedulers
services/   -> Business logic
views/      -> Discord UI views/buttons/modals
utils/      -> Shared helpers
data/       -> Runtime JSON storage
files/      -> UI icon assets
```

---

# Screenshots

_Add screenshots here later._

---

# Roadmap

- Web dashboard
- MySQL support
- Improved onboarding flow
- Raid analytics
- Multi-expansion support
- Guild recruitment tools

---

# License

Private project currently under active development.
