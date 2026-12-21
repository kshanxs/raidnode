<p align="center">
  <img src="docs/banner.png" width="100%" alt="RaidNode banner">
</p>

<p align="center">
  <img src="docs/logo.png" width="96" alt="RaidNode logo">
</p>

<h1 align="center">RaidNode</h1>

<p align="center">
  <b>Self-hosted, headless-ready village automation node for Clash of Clans.</b><br>
  Built for Linux homelabs running Docker and ReDroid, with an authenticated web console, optional <code>scrcpy</code> streaming, and resource-spend safety guards.
</p>

<p align="center">
  <a href="https://github.com/kshanxs/raidnode/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/kshanxs/raidnode/ci.yml?style=flat-square&label=CI&color=4CC38A&labelColor=19191B" alt="CI status"></a>
  <img src="https://img.shields.io/badge/version-2.1.19-FF3B5C?style=flat-square&labelColor=19191B" alt="Version 2.1.19">
  <img src="https://img.shields.io/badge/python-3.12%2B-FFB938?style=flat-square&labelColor=19191B" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/runtime-Docker%20%7C%20Linux%20%7C%20macOS%20%7C%20Windows-EDEDED?style=flat-square&labelColor=19191B" alt="Platforms">
  <img src="https://img.shields.io/badge/display-1600%C3%97900%20%40%20300%20DPI-A1A1A6?style=flat-square&labelColor=19191B" alt="1600x900 300 DPI">
</p>

<p align="center">
  <a href="#quick-start">Quick Start</a> &nbsp;·&nbsp;
  <a href="#architecture">Architecture</a> &nbsp;·&nbsp;
  <a href="#capabilities">Capabilities</a> &nbsp;·&nbsp;
  <a href="#web-console--security">Security</a> &nbsp;·&nbsp;
  <a href="docs/HOMELAB.md">Homelab Guide</a> &nbsp;·&nbsp;
  <a href="docs/strategy_presets.md">Strategy Presets</a> &nbsp;·&nbsp;
  <a href="#credits--attribution">Credits</a>
</p>

---

## Architecture

Everything runs on an internal bridge network. Only loopback ports (`127.0.0.1:5555` and `127.0.0.1:8765`) are published on the host — reach them over SSH tunnels or behind a password-protected reverse proxy.

```mermaid
flowchart LR
  User["Browser / Phone Shortcut"] -->|"SSH tunnel or Bearer auth"| Dash["RaidNode Web Console (:8765)"]
  Dash --> Core["RaidNode Engine (headless Python 3.12)"]
  Core -->|"ADB or scrcpy (auto-fallback)"| Android["ReDroid Android Container (:5555)"]
  Android -->|"Intel / AMD /dev/dri"| Game["Clash of Clans (1600x900, 300 DPI)"]
  Core -.->|"Alerts"| Notify["ntfy / Telegram / Discord"]
```

---

## Capabilities

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>Headless Homelab Stack</h3>
      Ships with <code>docker/docker-compose.homelab.yml</code> pairing a GPU-accelerated ReDroid container (<code>4g</code> cap) and non-root RaidNode container (<code>1g</code> cap). Updater checks stay disabled via <code>CRB_DISABLE_UPDATER=1</code>.
    </td>
    <td width="50%" valign="top">
      <h3>Authenticated Web Console</h3>
      Dark graphite single-page dashboard with <b>Control</b>, <b>Settings</b>, and <b>Logs</b> tabs, live <code>1600×900</code> feed, session loot telemetry, and phone pause/resume webhooks so opening CoC never triggers a device conflict.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>Fast Capture Transport</h3>
      Uses reliable ADB <code>screencap -p</code> / <code>input</code> by default. Switch to <code>EMULATOR_TRANSPORT=scrcpy</code> for low-latency streaming with automatic stale/corrupt frame teardown and fallback to ADB.
    </td>
    <td width="50%" valign="top">
      <h3>Safe Farming & Upgrades</h3>
      Supports Electro Dragons, Dragons + Riders, Valkyrie Quake, Super Minions, Super Barbarians, BArch/Goblins, Thrower Smash, custom CSV scripts, and <b>50% Loot Maxxing</b> with opt-in marginal-yield early exit.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>OCR Consensus Guards</h3>
      Optional multi-frame agreement (<code>SMART_OCR_CONSENSUS_FRAMES</code>) verifies readings before spending resources on walls or upgrades. Single-frame spikes abort cleanly without tapping.
    </td>
    <td width="50%" valign="top">
      <h3>Clan, Events & Multi-Account</h3>
      Exact troop/spell donations (including donation-only mode), Clan Games, Clan Capital, Builder Base, Supercell ID rotation, human-like scheduling, and optional War/CWL & Ranked attacks (off by default).
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>Notifications & Remote</h3>
      Built-in <b>Telegram</b> remote commands, <b>Discord</b> attack webhooks, and <b><code>ntfy</code></b> push alerts with optional PNG screenshot attachments.
    </td>
    <td width="50%" valign="top">
      <h3>Offline Replay & Tests</h3>
      Resolution scaling helpers (<code>source/coords.py</code>), red-line sanity validation with rate-limited diagnostics, screenshot replay CLI (<code>tools/replay_screenshots.py</code>), <code>pytest</code>, <code>ruff</code>, and CI.
    </td>
  </tr>
</table>

> **Safety default:** Every feature that spends resources, joins War/Ranked attacks, or changes exit logic stays **off** until you enable it.

---

## Quick Start

### 1. Docker Compose on a Linux Homelab

Full host setup (`binder_linux` / `binderfs`, `libhoudini` + GApps ReDroid image notes, one-time Play Store login via `scrcpy`, and KVM fallback) lives in **[`docs/HOMELAB.md`](docs/HOMELAB.md)**.

```bash
cp docker/.env.example docker/.env
# Set REDROID_IMAGE to an x86_64 image built with libhoudini (or libndk) + GApps
docker compose -f docker/docker-compose.homelab.yml up -d --build
```

Open the dashboard securely over SSH:

```bash
ssh -L 8765:127.0.0.1:8765 user@homelab
# Visit http://127.0.0.1:8765
```

### 2. Headless CLI

```bash
./launcher/bootstrap.sh --no-launch
CRB_EMULATOR_HOST=127.0.0.1 CRB_EMULATOR_PORT=5555 CRB_DISABLE_UPDATER=1 \
  ./.crb/venv/bin/python runtime/run_bot.py --headless --web-port 8765
```

### 3. Desktop GUI

| Platform | Command |
|---|---|
| Linux | `./start-raidnode.sh` |
| macOS | `./Start RaidNode.command` |
| Windows | `Start RaidNode.bat` |

### Target Device Requirements

- Resolution **1600 × 900** landscape, **300 DPI**
- Language **English**
- **ADB** reachable from RaidNode
- Optional: `tesseract-ocr` for account name reading and self-repairing button templates

---

## Web Console & Security

The embedded web server (`source/smart/webdash.py`) is hardened for self-hosted deployments:

- **Strict bind policy:** Binds `127.0.0.1` by default; `SMART_WEB_LAN=True` refuses to bind `0.0.0.0` without a password.
- **Session & Bearer auth:** `POST /api/login` issues an `HttpOnly; SameSite=Strict` cookie (capped at 64 active sessions with LRU eviction); scripts and phone shortcuts use `Authorization: Bearer`. Query-string `?t=` auth is rejected with `403`.
- **Browser defenses:** Validates `Host` headers against DNS rebinding, blocks cross-site `Sec-Fetch-Site` / foreign `Origin` mutations (`403`), enforces `Content-Type: application/json` (`415`), rejects `NaN`/`Infinity` JSON constants, rate-limits failed logins (`429`), and sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Content-Security-Policy`.
- **Safe writes:** Secret keys (`SMART_WEB_PASSWORD`, `SMART_TELEGRAM_TOKEN`, `SMART_DISCORD_WEBHOOK`, `SMART_NTFY_URL`) are masked on `GET /api/settings`, and `PATCH /api/settings` returns `409 Conflict` while the bot is running.

---

## Configuration

### Environment Overrides

| Variable | Default | Purpose |
|---|---|---|
| `CRB_EMULATOR_HOST` | `127.0.0.1` | Override ADB host before startup (e.g. `redroid`). |
| `CRB_EMULATOR_PORT` | `5555` | Override ADB port before startup. |
| `CRB_DISABLE_UPDATER` | unset | Set to `1` / `true` / `yes` to disable upstream update checks and pending auto-updates. |
| `CRB_WEB_PORT` | `8765` | Override the web dashboard port. |
| `CRB_WEB_ALLOWED_HOSTS` | unset | Comma-separated extra hostnames allowed by the `Host` header check (e.g. behind a reverse proxy). |
| `CRB_HEADLESS` | unset | Set to `1` to run offscreen with the web console forced on (automatic with `--headless`). |

### Opt-In Settings

| Key | Default | Description |
|---|---|---|
| `SMART_OCR_CONSENSUS_FRAMES` | `3` (UI) / `1` (noop) | Require majority agreement across 2–5 frames before tapping Upgrade (`1` disables). |
| `EMULATOR_TRANSPORT` | `'adb'` | Capture/input backend: `'adb'` or `'scrcpy'` (auto-falls back to ADB if unavailable or stale). |
| `LOOTMAX_DYNAMIC_EXIT` | `False` | End 50% Loot Maxxing early after 1 star once live loot yield falls below Smart Economy pace. |
| `LOOTMAX_MIN_BATTLE_SECONDS` | `10` | Minimum battle duration before marginal-yield early exit may trigger. |
| `SMART_NTFY_ENABLED` | `False` | Send push alerts (with optional PNG screenshots) via `ntfy`. |
| `SMART_NTFY_URL` | `''` | Full `http://` or `https://` topic URL (e.g. `https://ntfy.sh/your-topic`). |

---

## Development & Verification

All tests run completely offline without an emulator or ADB connection:

```bash
uv run --no-project --with pytest --with numpy --with opencv-python-headless pytest -v
uv run --no-project --with ruff ruff check source/coords.py source/transport source/smart/consensus.py source/smart/webdash.py source/smart/service.py source/updates/client.py runtime/run_bot.py tests tools/replay_screenshots.py
docker compose -f docker/docker-compose.homelab.yml config --quiet
```

Replay saved `1600×900` captures through offline vision detectors:

```bash
python tools/replay_screenshots.py path/to/screenshots --checks redline,damage,stars
```

---

## Credits & Attribution

RaidNode is a fork and rebrand built directly on top of:

- **[`PriyanshuGeTRekT/Clashofclans-REKTBOT`](https://github.com/PriyanshuGeTRekT/Clashofclans-REKTBOT)** (v2.1.19) — Upstream repository forked, extended, and rebranded as RaidNode.
- **ACBot Basic v1.6.7** — Reconstructed modules inherited from upstream keep their original ACBot source headers documenting that lineage.

---

## Disclaimer

- **Terms of Service:** Automating Clash of Clans or running it inside unofficial/containerized environments violates Supercell's Terms of Service and carries a risk of account suspension or bans. Use at your own risk.
- **Isolation:** Run RaidNode in a dedicated container, VM, or unprivileged user account, and never expose ADB (`5555`) or an unauthenticated dashboard to the public internet.
