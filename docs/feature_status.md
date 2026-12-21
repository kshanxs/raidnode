# Feature status

> **Status (2026-12-21): Checked against `main` at 06d69ab.** The tracker for what RaidNode has built and the code map from each code folder to the document that describes it.

## Features

| Feature | Status | Note | Document |
|---|---|---|---|
| Headless homelab stack (ReDroid + bot in Docker Compose) | Built | `docker/docker-compose.homelab.yml` | [Homelab guide](homelab.md) |
| Web console (control, settings, logs) | Built | Hourly loot chart, scheduler and instance status, log search and severity filter, redacted support bundle (`/api/hourly`, `/api/support.json`) | [README: Web Console & Security](../README.md#web-console--security) |
| ADB and scrcpy capture transport | Built | scrcpy falls back to ADB on stale or corrupt frames | [README: Capabilities](../README.md#capabilities) |
| Farming, attacks and Loot Maxxing | Built | No dedicated Barch Squad attack module yet | [README: Capabilities](../README.md#capabilities) |
| Strategic Rush upgrade order (`SMART_UPGRADE_ORDER = "strategic_rush"`) | Built | TH19 tier order, Dragon Duke war-aware demotion | [Strategy presets](strategy_presets.md) |
| Upgrade exclusions and priority (`AUTO_UPGRADE_EXCLUDE`, `AUTO_UPGRADE_PRIORITY`) | Built | Exclude fails closed when row titles cannot be read | [Strategy presets](strategy_presets.md) |
| Wall fill threshold (`WALL_START_FILL_PERCENT`) | Built | Clamped to 50-100% | [Strategy presets](strategy_presets.md) |
| Home and Builder Base switch on full storage (`BB_AUTO_SWITCH_ON_FULL`) | Built | Cooldown of `BB_INTERVAL_MINUTES` | [Strategy presets](strategy_presets.md) |
| Rest-window wake checks (`SCHED_REST_CHECK_MINUTES`) | Built | Keeps the original rest deadline | [Strategy presets](strategy_presets.md) |
| Donate standby with auto-refill (`DONATE_STANDBY_REFILL`) | Partly built | Elixir refill works; the Dark Elixir reader's screen region (`HOME_DARK_REGION`) is not yet checked on a live screenshot | [Strategy presets](strategy_presets.md) |
| Device resolution and DPI check | Built | Expects 1600x900 at 300 DPI | [README: Target Device Requirements](../README.md#target-device-requirements) |
| TH19 progression calculator (`tools/progression_calc.py`) | Built | Loot/hr, ore, CWL, Helper Hut and Ranked formulas | [Strategy presets](strategy_presets.md#calculator-cli) |
| Barch Squad farming attack | Planned | | [Strategy presets](strategy_presets.md) |

## Code map

| Folder | Document | What it holds |
|---|---|---|
| `source/attack` | [README: Capabilities](../README.md#capabilities) | Attack strategies, CSV scripts, deploy geometry |
| `source/crb` | [README: Configuration](../README.md#configuration) | Settings catalog and schema, device checks, desktop app shell |
| `source/profiles` | [README: Configuration](../README.md#configuration) | Profiles and config storage |
| `source/smart` | [Strategy presets](strategy_presets.md) | Upgrade planner, economy, ledger, farm runner, web console (`webdash.py`, see [README](../README.md#web-console--security)) |
| `source/transport` | [README: Architecture](../README.md#architecture) | ADB and scrcpy transports |
| `source/ui` | [README: Quick Start](../README.md#quick-start) | Desktop GUI |
| `source/updates` | [README: Architecture](../README.md#architecture) | Self-update client and engine |
| `source/utils` | [README: Architecture](../README.md#architecture) | Runtime paths, update checker |
| `runtime/CSV` | [README: Capabilities](../README.md#capabilities) | Bundled CSV attack scripts |
| `runtime/Tools` | [README: Architecture](../README.md#architecture) | uiautomator2 data |
| `runtime/assets` | [README: Architecture](../README.md#architecture) | Fonts, icons and images for the UI |
| `runtime/templates` | [README: Architecture](../README.md#architecture) | Screen-matching templates for vision |
