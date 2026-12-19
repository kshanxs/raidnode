# RaidNode Strategy Presets & Progression Guide

Ready-to-copy configuration presets grounded in community progression math (Strategic Rushing, Ore Economy, and Helper Hut ROI) and tailored to the settings available in RaidNode's web console and profile JSON files.

> **Important disclaimer:** Supercell prohibits gameplay automation, and no schedule, break pattern, or jitter eliminates account suspension/ban risk. Use conservative schedules and review your settings carefully.

---

## Key Research Takeaways

1. **Ore economy outweighs pure loot hoarding.**
   Daily Star Bonuses (scaled by league), continuous Clan Wars (primary Starry Ore source), and Raid Medals drive hero equipment progression far more than maxing Gold/Elixir storages early. Focus Blacksmith ore spends on 1–2 core equipment loadouts per hero rather than spreading ores evenly.

2. **Strategic Rushing priority order (`SMART_UPGRADE_ORDER = "strategic_rush"`).**
   RaidNode ranks visible Build-menu rows in the following tiers (ties broken by lowest cost first):
   1. **Offense core:** Town Hall, Clan Castle, Army Camps, Laboratory, Hero Hall, Pet House, Blacksmith, Barracks, Dark Barracks, Spell Factories, Workshop
   2. **Economy & Helper Hut:** Helper Hut, Storages, Mines, Collectors, Drills
   3. **Heroes** *(outside war)*: Barbarian King, Archer Queen, Grand Warden, Royal Champion, Minion Prince, Dragon Duke
   4. **Heavy / signature & merged defenses:** Monolith, Eagle Artillery, Scattershot, Inferno Tower, Firespitter, Spell Tower, Multi-Gear, Multi-Archer, Ricochet, X-Bow
   5. **Standard defenses & traps:** Wizard Tower, Air Defense, Tesla, Bomb Tower, Mortar, Archer Tower, Cannon, Air Sweeper, Traps
   6. **Other / unreadable rows**
   7. **Heroes** *(demoted during war when `SMART_WAR_AWARE_HEROES = true`)*
   8. **Walls** *(lowest priority — overflow sink only, never a progression gate)*

3. **Helper Hut investment math.**
   - **Builder's Apprentice** (~6,500–6,800 gems max) typically pays back sooner than the Lab Assistant for active accounts because building/hero time is usually the tighter bottleneck.
   - **Lab Assistant** helps speed research daily; stopping at mid-levels is a common F2P compromise to keep gems available for Epic Equipment.
   - **Daily assignment:** Keep both helpers assigned continuously via `HELPER_HUT_ENABLED`, `HELPER_APPRENTICE`, and `HELPER_LAB_ASSISTANT`.

4. **Resolution & DPI note.**
   RaidNode's template coordinates require **`1600×900` at `300 DPI`** (unlike some third-party Windows bots that target `240 DPI`). Check compatibility with `source/crb/devices.py`'s `probe_device()` or the web console support bundle export (`/api/support.json`).

---

## Preset 1: Strategic Rush (Fastest Overall Progression)

Prioritizes offense, economy, and war-safe hero upgrades, keeps helpers and lab busy, dumps overflow into walls at 90%, and switches to Builder Base when home storages fill up.

```json
{
  "SMART_UPGRADE_ORDER": "strategic_rush",
  "SMART_NEVER_IDLE": true,
  "SMART_WAR_AWARE_HEROES": true,
  "AUTO_UPGRADE_BUILDINGS": true,
  "AUTO_UPGRADE_LAB": true,
  "AUTO_UPGRADE_PETS": true,
  "AUTO_UPGRADE_KEEP_BUILDERS": 0,
  "AUTO_UPGRADE_PRIORITY": "none",
  "HELPER_HUT_ENABLED": true,
  "HELPER_APPRENTICE": true,
  "HELPER_LAB_ASSISTANT": true,
  "UPGRADE_WALLS": true,
  "WALL_START_FILL_PERCENT": 90,
  "BB_AUTO_SWITCH_ON_FULL": true,
  "BB_FARM_FIRST": "home",
  "SMART_ECON_NEXT": true,
  "SMART_SPEND_AWARE": true,
  "SMART_LEDGER": true,
  "SCHED_ACTIVE_HOURS_ENABLED": true,
  "SCHED_START_HOUR": 8,
  "SCHED_END_HOUR": 23,
  "SCHED_BREAKS_ENABLED": true,
  "SCHED_RETURN_ON_WORK_DONE": true,
  "SCHED_REST_CHECK_MINUTES": 30
}
```

---

## Preset 2: Ore-First & War-Ready

Protects war heroes during active Clan Wars, enables Clan Capital raids for Raid Medals, keeps Ranked Battles active, and enables Blacksmith equipment upgrades carefully with OCR consensus guardrails.

```json
{
  "SMART_UPGRADE_ORDER": "strategic_rush",
  "SMART_WAR_AWARE_HEROES": true,
  "SMART_OCR_CONSENSUS_FRAMES": 3,
  "AUTO_UPGRADE_BUILDINGS": true,
  "AUTO_UPGRADE_LAB": true,
  "AUTO_UPGRADE_EQUIPMENT": true,
  "RANKED_ATTACKS_ENABLED": true,
  "CAPITAL_RAIDS_ENABLED": true,
  "CAPITAL_MAX_RAIDS": 6,
  "HELPER_HUT_ENABLED": true,
  "HELPER_APPRENTICE": true,
  "HELPER_LAB_ASSISTANT": true,
  "SMART_LEDGER": true,
  "SCHED_ACTIVE_HOURS_ENABLED": true,
  "SCHED_START_HOUR": 9,
  "SCHED_END_HOUR": 22,
  "SCHED_BREAKS_ENABLED": true
}
```

> **Tip:** Before enabling `AUTO_UPGRADE_EQUIPMENT`, manually level only the 1–2 meta pieces per hero you want prioritized, because automatic Blacksmith clicks spend available ores on the first affordable item.

---

## Preset 3: Safe Maxer (Balanced Upgrades + Wall Reserve)

Reserves one builder so walls never stall behind multi-day defense upgrades, starts wall batches earlier (85%), uses random breaks without rest wake-ups, and prefers lower-cost visible upgrades first.

```json
{
  "SMART_UPGRADE_ORDER": "cheapest",
  "SMART_WAR_AWARE_HEROES": true,
  "AUTO_UPGRADE_BUILDINGS": true,
  "AUTO_UPGRADE_LAB": true,
  "AUTO_UPGRADE_KEEP_BUILDERS": 1,
  "AUTO_UPGRADE_PRIORITY": "walls",
  "UPGRADE_WALLS": true,
  "WALL_START_FILL_PERCENT": 85,
  "BB_AUTO_SWITCH_ON_FULL": true,
  "BB_FARM_FIRST": "home",
  "HELPER_HUT_ENABLED": true,
  "HELPER_APPRENTICE": true,
  "HELPER_LAB_ASSISTANT": true,
  "SCHED_ACTIVE_HOURS_ENABLED": true,
  "SCHED_START_HOUR": 10,
  "SCHED_END_HOUR": 22,
  "SCHED_BREAKS_ENABLED": true,
  "SCHED_RETURN_ON_WORK_DONE": false
}
```

---

## Preset 4: Donate Standby (With Auto-Refill)

Stays in clan chat filling requests immediately (with jittered chat polling), then switches to farming whenever Elixir drops below `1,000,000` and returns to standby at `1,250,000` (`1.25x` hysteresis).

```json
{
  "DONATE_ONLY": true,
  "DONATE_REQUESTED": true,
  "DONATE_ONLY_POLL_SECONDS": 2,
  "DONATE_STANDBY_REFILL": true,
  "DONATE_REFILL_MIN_ELIXIR": 1000000,
  "DONATE_REFILL_MIN_DARK": 20000,
  "SCHED_ACTIVE_HOURS_ENABLED": true,
  "SCHED_START_HOUR": 8,
  "SCHED_END_HOUR": 23,
  "SCHED_BREAKS_ENABLED": true,
  "SCHED_RETURN_ON_WORK_DONE": true,
  "SCHED_REST_CHECK_MINUTES": 45
}
```

> **Note:** RaidNode currently reads Home **Gold** and **Elixir** counters directly via `vision.read_loot()`. `DONATE_REFILL_MIN_DARK` is registered in the catalog and enforced by `donate.needs_refill()` / `refill_complete()` once a live dark-elixir counter value is supplied.

---

## Cross-Platform Launch Quick Reference

| Environment | Launch | Web Console / Diagnostics |
|---|---|---|
| macOS desktop | `./Start RaidNode.command` | Local web console on `http://127.0.0.1:8765` |
| Linux desktop | `./start-raidnode.sh` | Same; uses `launcher/bootstrap.sh` |
| Linux server / Docker (headless) | `launcher/bootstrap.sh --headless` (skips `PySide6.QtWidgets` probe) | Authenticated `/api/hourly`, `/api/support.json`, scheduler/instances cards, log search/severity/follow |

All secrets in `SECRET_KEYS` (`SMART_WEB_PASSWORD`, `SMART_TELEGRAM_TOKEN`, `SMART_DISCORD_WEBHOOK`, `SMART_NTFY_URL`) are redacted automatically in downloaded support bundles.
