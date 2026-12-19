<p align="center">
  <img src="docs/logo.png" width="128" alt="RaidNode logo">
</p>

<h1 align="center">RaidNode</h1>

<p align="center"><b>Self-hosted, headless-ready village automation node for Clash of Clans.</b><br>
Runs inside Docker alongside ReDroid on a Linux homelab — or locally on Windows, macOS, and Linux — with an authenticated web dashboard, optional <code>scrcpy</code> streaming, and safety guards built in.</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-2.1.19-FF3B5C?style=for-the-badge" alt="version 2.1.19">
  <img src="https://img.shields.io/badge/Docker%20%7C%20Linux%20%7C%20macOS%20%7C%20Windows-1B2142?style=for-the-badge" alt="Platforms">
  <img src="https://img.shields.io/badge/python-3.12-FFB938?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/resolution-1600%C3%97900%20%40%20300%20DPI-22D39A?style=for-the-badge" alt="1600x900 300 DPI">
</p>

---

## Highlights

| Area | What RaidNode does |
|---|---|
| **Headless Homelab Stack** | Ships with a Docker Compose setup ([`docker/docker-compose.homelab.yml`](docker/docker-compose.homelab.yml)) pairing a GPU-accelerated ReDroid Android container and headless RaidNode container, bound strictly to `127.0.0.1` (`5555` ADB, `8765` web dashboard). Full guide in [`docs/HOMELAB.md`](docs/HOMELAB.md). |
| **Hardened Web Dashboard** | Dependency-free dark UI with **Control**, **Settings**, and **Logs** tabs. Uses `HttpOnly; SameSite=Strict` session cookies (or `Authorization: Bearer`) — query-string `?t=` auth is rejected, secrets are masked on read, and `SMART_WEB_LAN=True` refuses to bind `0.0.0.0` without a password. Includes `/api/catalog`, `/api/settings` (`409` while running), and `/api/webhook/pause` + `/api/webhook/resume` so your phone can pause the node before opening the game. |
| **Fast Capture Transport** | Defaults to reliable ADB `screencap -p` / `input`, with an optional headless **`scrcpy` streaming transport** (`EMULATOR_TRANSPORT=scrcpy`) that automatically tears down stale/corrupt frames and falls back to ADB without crashing. |
| **Farming & 50% Loot Maxxing** | Supports Electro Dragons, Dragons + Riders, Valkyrie Quake, Super Minions, Super Barbarians, BArch/Goblins, Thrower Smash, custom CSV scripts, and fast **50% Loot Maxxing** raids. Includes an opt-in **marginal-yield early exit** (`LOOTMAX_DYNAMIC_EXIT`, default off, never exits before securing 1 star). |
| **Safe Upgrades & Village Chores** | Resource collection, loot cart, free event rewards, obstacle clearing, Helper Hut, Super Troops, and upgrades for buildings, heroes, lab, pets, equipment, and walls. Optional **multi-frame OCR consensus guard** (`SMART_OCR_CONSENSUS_FRAMES`) prevents single-frame misreads from spending resources. |
| **Clan, Events & Multi-Account** | Troop requests & exact donations (including donation-only mode), Clan Games, Clan Capital raids, Builder Base mode, optional War/CWL & Ranked attacks (**off by default**), and Supercell ID multi-account rotation with human-like scheduling. |
| **Alerts & Remote Control** | Optional **Telegram** bot remote, **Discord** webhooks, and **`ntfy`** push notifications with screenshot attachments (`SMART_NTFY_ENABLED`, `SMART_NTFY_URL`). |
| **Offline Testing & Validation** | Resolution scaling helpers (`source/coords.py`), red-line sanity validation with rate-limited diagnostic captures (`runtime/logs/redline_bad/`), an offline screenshot replay CLI (`tools/replay_screenshots.py`), `pytest`, `ruff`, and GitHub Actions CI. |

All features that spend resources, attack in war/ranked, or change exit behavior stay **off** until you turn them on.

---

## Quick Start

### Option 1: Docker Compose on a Linux Homelab (Recommended)

See [`docs/HOMELAB.md`](docs/HOMELAB.md) for `binder_linux` setup, `libhoudini` + GApps ReDroid image notes, one-time Play Store / Supercell ID login over an SSH tunnel, and KVM fallback.

```bash
cp docker/.env.example docker/.env
# Set REDROID_IMAGE to your libhoudini + GApps ReDroid image tag
docker compose -f docker/docker-compose.homelab.yml up -d --build
```

Access the dashboard safely via SSH tunnel:

```bash
ssh -L 8765:127.0.0.1:8765 user@your-homelab
# Open http://127.0.0.1:8765
```

### Option 2: Headless CLI (Linux)

```bash
./launcher/bootstrap.sh --no-launch
CRB_EMULATOR_HOST=127.0.0.1 CRB_EMULATOR_PORT=5555 CRB_DISABLE_UPDATER=1 \
  ./.crb/venv/bin/python runtime/run_bot.py --headless --web-port 8765
```

### Option 3: Desktop GUI

- **Linux:** `./start-raidnode.sh`
- **macOS:** `./Start RaidNode.command`
- **Windows:** `Start RaidNode.bat`

### Emulator Requirements

- Resolution: **1600 × 900** landscape, **300 DPI**
- Game language: **English**
- **ADB** enabled and reachable from RaidNode
- Optional system package: `tesseract-ocr` (for account name OCR and self-repairing button templates)

---

## Environment Overrides

| Variable | Purpose |
|---|---|
| `CRB_EMULATOR_HOST` | Override ADB host before startup (e.g. `redroid` or `127.0.0.1`). |
| `CRB_EMULATOR_PORT` | Override ADB port before startup (e.g. `5555`). |
| `CRB_DISABLE_UPDATER` | Set to `1` / `true` / `yes` to disable upstream update checks and pending auto-updates (recommended for Docker / fork deployments). |
| `CRB_WEB_PORT` | Override the web dashboard port (default `8765`). |
| `CRB_HEADLESS` | Set to `1` to run offscreen with the web dashboard forced on (automatic with `--headless`). |

---

## New Opt-In Settings

| Key | Default | Description |
|---|---|---|
| `SMART_OCR_CONSENSUS_FRAMES` | `3` (UI) / `1` (noop) | Require majority agreement across 2–5 frames before tapping Upgrade on walls or buildings (`1` disables). |
| `EMULATOR_TRANSPORT` | `'adb'` | Capture/input backend: `'adb'` or `'scrcpy'` (auto-falls back to ADB if unavailable or stale). |
| `LOOTMAX_DYNAMIC_EXIT` | `False` | End 50% Loot Maxxing early after 1 star once live loot yield falls below Smart Economy pace. |
| `LOOTMAX_MIN_BATTLE_SECONDS` | `10` | Minimum battle time before marginal-yield early exit may trigger. |
| `SMART_NTFY_ENABLED` | `False` | Send push alerts (with optional PNG screenshots) via `ntfy`. |
| `SMART_NTFY_URL` | `''` | Full `http://` or `https://` topic URL (e.g. `https://ntfy.sh/your-topic`). |

---

## Development & Testing

No live emulator or ADB connection is needed to run the offline test suite:

```bash
uv run --no-project --with pytest --with numpy --with opencv-python-headless pytest -v
uv run --no-project --with ruff ruff check tests tools source/coords.py source/transport source/smart/consensus.py source/smart/webdash.py source/smart/service.py source/updates/client.py runtime/run_bot.py
```

Replay saved `1600×900` screenshots through offline detectors:

```bash
python tools/replay_screenshots.py path/to/screenshots --checks redline,damage,stars
```

Validate the homelab Compose stack:

```bash
docker compose -f docker/docker-compose.homelab.yml config --quiet
```

---

## Credits & Attribution

RaidNode is a fork and rebrand built directly on top of the following codebase(s):

- **[`PriyanshuGeTRekT/Clashofclans-REKTBOT`](https://github.com/PriyanshuGeTRekT/Clashofclans-REKTBOT)** (v2.1.19) — Upstream base repository that RaidNode forks, extends, and rebrands.
- **ACBot Basic v1.6.7** — Reconstructed modules inherited from upstream retain their original ACBot source headers documenting that lineage.

---

## Disclaimer

- **Terms of Service:** Automating Clash of Clans or running it in unofficial/containerized environments violates Supercell's Terms of Service and carries a risk of account suspension or permanent bans. Use at your own risk.
- **Isolation:** Always run RaidNode inside a dedicated container, VM, or unprivileged user account, and never expose ADB (`5555`) or an unauthenticated dashboard to the public internet.
