# RaidNode Strategy Presets & TH19 Progression Guide (Dec 2026 Baseline)

Ready-to-copy RaidNode configuration presets grounded in the **TH19 ("Clash of Titans", Nov 16, 2026)** progression, Ore economy, and Helper Hut math.

> **Important disclaimer:** Supercell prohibits gameplay automation, and no schedule, break pattern, or jitter eliminates account suspension/ban risk. Use conservative schedules and review your settings carefully.
>
> **Live verification reminder:** Supercell frequently updates timers, Ore payouts, Equipment costs, and Helper rates. Re-check official patch notes, BDLegend (`@bdlegendcoc`), iTzu, and Clash Wiki before locking in long-term plans.

---

## Key TH19 (Dec 2026) Research & Formulas

### 1. Star Bonus Ores Are Town Hall-Gated (NOT League-Gated)
> **Outdated myth purged:** Mid-2026 guides claiming Star Bonus Ores scale with Ranked League placement are obsolete. Daily Star Bonus Ores depend **strictly on Town Hall level**—a rushed TH19 earns the same Star Bonus Ore as a maxed TH19. Every day spent below TH19 permanently forfeits Ore income.

$$E_{\text{daily}} = \text{StarBonus}_{\text{TH}} \times (1 + 0.06) + \text{WarOre}_{\text{daily}}$$

- **TH13 baseline:** `1,823 Shiny / 89.36 Glowy / 5.06 Starry` per day.
- **TH19 baseline:** `2,806 Shiny / 131.22 Glowy / 9.18 Starry` per day.
- **Time-to-max bottleneck:** `T_max = max(C_shiny / E_shiny, C_glowy / E_glowy, C_starry / E_starry)`
- **Prospector Paradox:** Blacksmith gem baselines are `0.5g Shiny / 3g Glowy / 20g Starry`. Converting the 23h cap (`2,000 Shiny -> 2 Starry`) destroys 96% of gem-equivalent value (`1,000g -> 40g`), *but* lifts TH19 Starry income `9.18 -> 11.18/day` (Starry floor drops `76.8d -> 63.1d`). **Trap:** converting every single day drops net Shiny to `806/day` and flips the Legendary bottleneck to Shiny (`99.0d` > `76.8d`!) — only convert surplus above `~1,265 Shiny/day` (use `clashify.app` to equalize bottlenecks).

### 2. Strategic Rushing Priority Order (`SMART_UPGRADE_ORDER = "strategic_rush"`)
RaidNode ranks visible Build-menu rows in these tiers (ties broken by lowest cost first):
1. **Offense core (0):** Town Hall, Laboratory, Hero Hall, Army Camps, Clan Castle, Blacksmith, Pet House, Squad Barracks, Dark Barracks, Barracks, Dark Spell Factory, Spell Factory, Workshop
2. **Heroes (1, outside war):** Dragon Duke (#1 TH19 hero priority), Barbarian King, Archer Queen, Grand Warden, Royal Champion, Minion Prince
3. **Heavy / TH19 signature defenses (2):** Spiky Tower, Firecracker Tower, Builder Hut *(+5 HP/s repair counters Revenge Deck — prioritize before X-Bows/ADs)*, Monolith, Eagle Artillery, Scattershot, Inferno Tower, Firespitter, Spell Tower, Multi-Gear, Multi-Archer, Ricochet, X-Bow
4. **Helper Hut & storages (3):** Helper Hut, Gold/Elixir/Dark Storages *(skip unless blocked; Gold Pass users often defer)*
5. **Standard defenses & traps (4):** Wizard Tower, Air Defense, Spring Trap *(push 10th to Lvl 5 for the 18-capacity breakpoint)*, Seeking Air Mine, Skeleton Trap, Tornado Trap, Tesla, Bomb Tower, Mortar, Archer Tower, Cannon, Air Sweeper, Traps/Bombs
6. **Collectors (5):** Gold Mine, Elixir Collector, Dark Elixir Drill
7. **Other / unrecognized (6):** e.g., Guardian Shrine
8. **Heroes during war (7):** demoted when `SMART_WAR_AWARE_HEROES = true`
9. **Walls (8):** overflow sink only — never a progression gate

> **Squad Barracks trap:** Do **not** let `AUTO_UPGRADE_BUILDINGS` blindly max Squad Barracks early (~98 days wasted). Stop manually at the level that unlocks your primary war squad (e.g., Lvl 5 for Balloon Squad), and set `"AUTO_UPGRADE_EXCLUDE": "squad barracks"` once unlocked.

### 3. Farming Meta: 250M+/Hour Barch Squad
$$\text{Loot/Hr} = \left(\frac{3{,}600}{t_{\text{attack}} + t_{\text{search}}}\right) \times \left(\text{LeagueBonus} + \text{OuterLoot}\right)$$

- **Setup:** Level 1 Squad Barracks + full Barch Squads + Earthquakes + instant-damage equipment (Spiky Ball, Giant Arrow, Rocket Backpack) hitting 50% in ~10–20s to collect the Ranked League Loot Bonus (up to `410K Gold/Elixir + 3K DE` in Legend 1).
- **Note:** RaidNode does not yet ship a dedicated `barch_squad` attack module; use `SMART_ECON_NEXT` + `LOOTMAX_ENABLED` for loot/hr filtering and fast exits today.

### 4. Helper Hut Break-Even & CWL Medal Math
- **Helper break-even vs. base Goblin Builder** (`40g/day` flat, `G` = gem cost for `+1 hr/day`):
  $$D_{\text{break-even}} = \frac{G}{40 / 24} = 0.6 \times G$$
  - `500g` = `300d` base / `600d` Hammer Jam
  - `750g` = `450d` base / `900d` Hammer Jam
  - `1,000g` = `600d` base / `1,200d` Hammer Jam
  - **Optimal rule:** Alternate **Lab Assistant** and **Apprentice Builder** to always buy the lowest gem tier first. **Never buy Alchemist** if you actively farm.
- **CWL Medals (`Effective Hrs/Medal = 9B / (30 × M_event × M_GP)`):**
  - Normal (`B=6, M=1.0`): 4 Builder Potions = `9.0d` (`1.8 hrs/medal`) -> Hammers win above 9d.
  - Hammer Jam (`M_event=0.5, B=6`): F2P = `3.6 hrs/medal` (**18.0d**); w/ Gold Pass (`M_GP=0.8`) = `4.5 hrs/medal` (**22.5d**), beating a 16d Hammer (`3.2 hrs/medal`) by **12.5% / 40.6%**.

### 5. TH19 Lab, Hero Equipment & Pet Cheatsheet
- **Lab priority:** Power Potion to test TH19 armies -> 1–2 war armies + their squad -> **Archers** (unlocks stronger **Archer Hall** Town Hall defense).
- **1-Hero Hybrid Book Rule:** Level 1 hero to 8-day timers, then Books of Heroes only (**Dragon Duke:** 55d to 8d timers vs. **Royal Champion:** 116d; if TH13->TH15 takes `<61d`, wait for Dragon Duke).
- **S-Tier Pets:** Phoenix, Spirit Fox, Frosty, Sneezy *(Greedy Raven is S-tier on Minion Prince; skip L.A.S.S.I, Mighty Yak, Electro Owl, Diggy at TH16+)*.
- **6th Builder (B.O.B):** Rush BH9 -> 3 Gear-Ups (Book the 14d Multi-Mortar) -> Multi-Mortar L9 -> Baby Dragon L18 -> Combined Hero L45 (BM 23 + BC 22).

### 6. Resolution & DPI Requirement
RaidNode's templates require **`1600×900` at `300 DPI`** (unlike some Windows-only bots using `240 DPI`). Check with `source/crb/devices.py` `probe_device()` or `/api/support.json`.

---

## Preset 1: TH19 Strategic Rush (Fastest Overall Progression)

```json
{
  "SMART_UPGRADE_ORDER": "strategic_rush",
  "SMART_NEVER_IDLE": true,
  "SMART_WAR_AWARE_HEROES": true,
  "AUTO_UPGRADE_BUILDINGS": true,
  "AUTO_UPGRADE_EXCLUDE": "squad barracks",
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

## Preset 2: Ore-First & War-Ready

```json
{
  "SMART_UPGRADE_ORDER": "strategic_rush",
  "SMART_WAR_AWARE_HEROES": true,
  "SMART_OCR_CONSENSUS_FRAMES": 3,
  "AUTO_UPGRADE_BUILDINGS": true,
  "AUTO_UPGRADE_EXCLUDE": "squad barracks",
  "AUTO_UPGRADE_LAB": true,
  "AUTO_UPGRADE_EQUIPMENT": false,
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

> **Skeptical warning:** `AUTO_UPGRADE_EQUIPMENT` is set to `false` by default here because automatic Blacksmith clicks spend scarce Starry/Glowy Ore on the first affordable item instead of hitting your exact Minimum Viable Levels (e.g., Rocket Backpack 24, Fireball 24, Action Figure 21+, Electro Boots 15+). Upgrade equipment manually or verify your Blacksmith list first.

## Preset 3: Safe Maxer (Balanced + Wall Reserve)

```json
{
  "SMART_UPGRADE_ORDER": "cheapest",
  "SMART_WAR_AWARE_HEROES": true,
  "AUTO_UPGRADE_BUILDINGS": true,
  "AUTO_UPGRADE_EXCLUDE": "squad barracks",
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

## Preset 4: Donate Standby (With Auto-Refill)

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

> **Note:** RaidNode now reads Home **Gold**, **Elixir**, and **Dark Elixir** via `vision.read_home_resources()` (using `HOME_DARK_REGION` in `source/fixed_points.py`, which follows the 62px row cadence under `LOOT_BAR_DARK_REGION`). If Dark Elixir returns `None` on your emulator resolution, verify `HOME_DARK_REGION` against a live screenshot; `None` is safely ignored so it never triggers a false refill.

### Calculator CLI
Run the exact TH19 formulas offline with your live patch constants:

```bash
python3 tools/progression_calc.py cwl --builders 6 --hammer-days 16 --event-mult 0.5 --gp-mult 0.8
python3 tools/progression_calc.py helper --gems 500 --event-mult 1.0
python3 tools/progression_calc.py loot --t-attack 15 --t-search 5 --league-bonus 823000 --outer-loot 600000
python3 tools/progression_calc.py ore-ttm --shiny-cost 79760 --glowy-cost 5100 --starry-cost 705 \
  --shiny-day 2806 --glowy-day 131.22 --starry-day 9.18
```

---

## Cross-Platform Launch Quick Reference

| Environment | Launch | Web Console / Diagnostics |
|---|---|---|
| macOS desktop | `./Start RaidNode.command` | `http://127.0.0.1:8765` |
| Linux desktop | `./start-raidnode.sh` | Same; uses `launcher/bootstrap.sh` |
| Linux server / Docker (headless) | `launcher/bootstrap.sh --headless` | Authenticated `/api/hourly`, `/api/support.json`, scheduler/instances cards, log search/severity/follow |

All `SECRET_KEYS` (`SMART_WEB_PASSWORD`, `SMART_TELEGRAM_TOKEN`, `SMART_DISCORD_WEBHOOK`, `SMART_NTFY_URL`) are automatically redacted in support bundles.
