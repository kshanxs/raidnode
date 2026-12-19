from types import SimpleNamespace

import defaults
import farming
import fixed_points as fp
import vision as vision_mod
from crb import settings_catalog
from smart import planner
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import progression_calc  # noqa: E402


NEW_SETTING_DEFAULTS = {
    'AUTO_UPGRADE_EXCLUDE': '',
    'WALL_START_FILL_PERCENT': 90,
    'AUTO_UPGRADE_PRIORITY': 'none',
    'BB_AUTO_SWITCH_ON_FULL': False,
    'BB_FARM_FIRST': 'home',
    'SCHED_RETURN_ON_WORK_DONE': False,
    'SCHED_REST_CHECK_MINUTES': 30,
    'DONATE_STANDBY_REFILL': False,
    'DONATE_REFILL_MIN_ELIXIR': 1_000_000,
    'DONATE_REFILL_MIN_DARK': 20_000,
}


def test_new_settings_registered_in_defaults_and_catalog():
    by_key = {entry['key']: entry for entry in settings_catalog.SETTINGS}
    for key, expected in NEW_SETTING_DEFAULTS.items():
        assert hasattr(defaults, key), f'{key} missing in defaults.py'
        assert getattr(defaults, key) == expected
        assert key in by_key, f'{key} missing in settings_catalog.py'
        assert by_key[key]['default'] == expected

    order_entry = by_key['SMART_UPGRADE_ORDER']
    choice_values = [c[0] for c in order_entry['choices']]
    assert 'strategic_rush' in choice_values


def test_strategic_rush_rank_tiers_and_edge_cases():
    assert 'duke' in planner.HERO_WORDS
    assert planner.strategic_rush_rank('Clan Castle') == 0
    assert planner.strategic_rush_rank('Army Camp') == 0
    assert planner.strategic_rush_rank('Blacksmith') == 0
    assert planner.strategic_rush_rank('Squad Barracks') == 0
    assert planner.strategic_rush_rank('Dragon Duke') == 1
    assert planner.strategic_rush_rank('Barbarian King') == 1
    assert planner.strategic_rush_rank('Archer Queen', war_on=True) == 7
    assert planner.strategic_rush_rank('Dragon Duke', war_on=True) == 7
    assert planner.strategic_rush_rank('Spiky Tower') == 2
    assert planner.strategic_rush_rank('Firecracker Tower') == 2
    assert planner.strategic_rush_rank("Builder's Hut") == 2
    assert planner.strategic_rush_rank('Monolith') == 2
    assert planner.strategic_rush_rank('Inferno Tower') == 2
    assert planner.strategic_rush_rank('Helper Hut') == 3
    assert planner.strategic_rush_rank('Elixir Storage') == 3
    assert planner.strategic_rush_rank('Spring Trap') == 4
    assert planner.strategic_rush_rank('Seeking Air Mine') == 4  # not misclassified as 'king'
    assert planner.strategic_rush_rank('Cannon') == 4
    assert planner.strategic_rush_rank('Gold Mine') == 5
    assert planner.strategic_rush_rank('Guardian Shrine') == 6
    assert planner.strategic_rush_rank('Wall Wrecker') == 6  # siege machine, not a wall
    assert planner.strategic_rush_rank('Unknown Relic') == 6
    assert planner.strategic_rush_rank('Wall') == 8
    assert planner.strategic_rush_rank('Wall level 17') == 8


def test_order_cards_strategic_rush_sorts_by_tier_then_cost(monkeypatch):
    cards = [
        (0, 100),   # Wall
        (100, 200), # Cannon
        (200, 300), # Dragon Duke
        (300, 400), # Clan Castle (expensive)
        (400, 500), # Army Camp (cheaper)
        (500, 600), # Gold Storage
        (600, 700), # Spiky Tower
        (700, 800), # Gold Mine
    ]
    titles = {
        cards[0]: 'Wall',
        cards[1]: 'Cannon',
        cards[2]: 'Dragon Duke',
        cards[3]: 'Clan Castle',
        cards[4]: 'Army Camp',
        cards[5]: 'Gold Storage',
        cards[6]: 'Spiky Tower',
        cards[7]: 'Gold Mine',
    }
    costs = {
        cards[0]: 5_000_000,
        cards[1]: 2_000_000,
        cards[2]: 150_000,
        cards[3]: 18_000_000,
        cards[4]: 12_000_000,
        cards[5]: 4_000_000,
        cards[6]: 16_000_000,
        cards[7]: 3_000_000,
    }
    monkeypatch.setattr(planner, 'read_title', lambda _s, c: titles[tuple(c)])
    monkeypatch.setattr(planner, 'read_cost', lambda _s, c: costs[tuple(c)])
    monkeypatch.setitem(planner._war, 'active', False)

    ordered = planner.order_cards({'SMART_UPGRADE_ORDER': 'strategic_rush'}, None, cards)
    assert [titles[c] for c in ordered] == [
        'Army Camp',
        'Clan Castle',
        'Dragon Duke',
        'Spiky Tower',
        'Gold Storage',
        'Cannon',
        'Gold Mine',
        'Wall',
    ]

    # When war is active and SMART_WAR_AWARE_HEROES is on, hero drops after collectors (before walls).
    monkeypatch.setitem(planner._war, 'active', True)
    war_ordered = planner.order_cards(
        {'SMART_UPGRADE_ORDER': 'strategic_rush', 'SMART_WAR_AWARE_HEROES': True},
        None,
        cards,
    )
    assert [titles[c] for c in war_ordered] == [
        'Army Camp',
        'Clan Castle',
        'Spiky Tower',
        'Gold Storage',
        'Cannon',
        'Gold Mine',
        'Dragon Duke',
        'Wall',
    ]


def test_rest_work_check_skips_launch_when_nothing_due(monkeypatch):
    launched = []
    adb_stub = SimpleNamespace(launch_app=lambda pkg: launched.append(pkg))
    vision_stub = SimpleNamespace(is_home_village=lambda: True)
    monkeypatch.setattr(farming.helperhut, 'due', lambda _cfg: False)
    monkeypatch.setattr(farming.upgrades, 'due', lambda _cfg, _kind: False)

    assert farming._run_rest_work_check(adb_stub, vision_stub, {}) == 'idle'
    assert launched == []


def test_rest_work_check_launches_and_runs_due_tasks(monkeypatch):
    events = []
    adb_stub = SimpleNamespace(launch_app=lambda pkg: events.append(('launch', pkg)))
    vision_stub = SimpleNamespace(is_home_village=lambda: True)
    monkeypatch.setattr(farming.helperhut, 'due', lambda _cfg: True)
    monkeypatch.setattr(farming.helperhut, 'run', lambda _v, _cfg: events.append(('helperhut', None)))
    monkeypatch.setattr(farming.upgrades, 'due', lambda _cfg, kind: kind == 'builders')
    monkeypatch.setattr(farming.upgrades, 'run', lambda _v, _cfg: events.append(('upgrades', None)))
    monkeypatch.setattr(farming.builder_base, 'on_builder_base', lambda _v: False)
    monkeypatch.setattr(farming, 'click_point', lambda _a, _p: events.append(('safe_close', None)))
    monkeypatch.setattr(farming, 'zoom_out_home', lambda _v: events.append(('zoom_home', None)))
    monkeypatch.setattr('control.BotControl.running', True)

    assert farming._run_rest_work_check(adb_stub, vision_stub, {}) == 'checked'
    assert [e[0] for e in events] == ['launch', 'safe_close', 'zoom_home', 'helperhut', 'upgrades']


def test_card_allowed_respects_auto_upgrade_exclude(monkeypatch):
    monkeypatch.setattr(planner, 'read_title', lambda _s, _c: 'Squad Barracks')
    assert planner.card_allowed({'AUTO_UPGRADE_EXCLUDE': 'squad barracks'}, 'builders', None, (0, 50)) is False
    assert planner.card_allowed({'AUTO_UPGRADE_EXCLUDE': 'guardian shrine'}, 'builders', None, (0, 50)) is True

    # Fail closed if Tesseract cannot read titles while AUTO_UPGRADE_EXCLUDE is configured.
    monkeypatch.setattr(planner, 'read_title', lambda _s, _c: '')
    assert planner.card_allowed({'AUTO_UPGRADE_EXCLUDE': 'squad barracks'}, 'builders', None, (0, 50)) is False


def test_vision_read_home_resources_single_grab(monkeypatch):
    assert hasattr(fp, 'HOME_DARK_REGION')
    v = object.__new__(vision_mod.Vision)
    grabs = []
    v.grab = lambda: grabs.append(1) or 'fake_screen'
    reads = {
        fp.HOME_GOLD_REGION: 12_345_678,
        fp.HOME_ELIXIR_REGION: 9_876_543,
        fp.HOME_DARK_REGION: 123_456,
    }
    monkeypatch.setattr(v, '_read_counter_digits', lambda _scr, reg: reads[reg])

    res = v.read_home_resources()
    assert res == {'gold': 12_345_678, 'elixir': 9_876_543, 'dark': 123_456}
    assert len(grabs) == 1

    # Unreadable dark counter returns None rather than 0.
    reads[fp.HOME_DARK_REGION] = None
    assert v.read_dark(screen='fake_screen') is None


def test_progression_calc_matches_th19_baseline():
    # CWL: Normal 6 builders = 9.0d (1.8 hrs/medal); Hammer Jam F2P = 18.0d (3.6); GP = 22.5d (4.5).
    norm = progression_calc.cwl_potion_vs_hammer(builders=6, hammer_days=16, event_mult=1.0, gp_mult=1.0)
    assert norm['potion_days_per_120_medals'] == 9.0
    assert norm['potion_hrs_per_medal'] == 1.8
    assert norm['winner'] == 'hammer'

    hj_f2p = progression_calc.cwl_potion_vs_hammer(builders=6, hammer_days=16, event_mult=0.5, gp_mult=1.0)
    assert hj_f2p['potion_days_per_120_medals'] == 18.0
    assert hj_f2p['potion_hrs_per_medal'] == 3.6
    assert hj_f2p['winner'] == 'builder_potions'
    assert hj_f2p['potion_advantage_pct'] == 12.5

    hj_gp = progression_calc.cwl_potion_vs_hammer(builders=6, hammer_days=16, event_mult=0.5, gp_mult=0.8)
    assert hj_gp['potion_days_per_120_medals'] == 22.5
    assert hj_gp['potion_hrs_per_medal'] == 4.5
    assert hj_gp['potion_advantage_pct'] == 40.62

    # Helper Hut break-even: 0.6 * G base, 1.2 * G in Hammer Jam.
    assert progression_calc.helper_break_even_days(500, event_mult=1.0) == 300.0
    assert progression_calc.helper_break_even_days(500, event_mult=0.5) == 600.0
    assert progression_calc.helper_break_even_days(750, event_mult=1.0) == 450.0
    assert progression_calc.helper_break_even_days(1000, event_mult=1.0) == 600.0

    # Prospector Shiny -> Starry destroys 96% gem-equivalent value.
    arb = progression_calc.prospector_shiny_to_starry(2000, 2)
    assert arb['gem_in'] == 1000.0
    assert arb['gem_out'] == 40.0
    assert arb['value_destroyed_pct'] == 96.0

    # TH19 Legendary ore time-to-max is Starry-bottlenecked at ~76.8d.
    ttm = progression_calc.ore_time_to_max(79760, 5100, 705, 2806, 131.22, 9.18)
    assert ttm['bottleneck'] == 'starry'
    assert round(ttm['max_days'], 1) == 76.8

    # Naive 2,000 Shiny/day Prospector conversion leaves only 806 Shiny/day, flipping the
    # bottleneck to Shiny (99.0d — worse than 76.8d!).
    ttm_naive = progression_calc.ore_time_to_max(79760, 5100, 705, 806, 131.22, 11.18)
    assert ttm_naive['bottleneck'] == 'shiny'
    assert round(ttm_naive['max_days'], 1) == 99.0

    # Equalized conversion (keeping >= 1,265 Shiny/day) achieves the 63.1d Starry floor.
    ttm_balanced = progression_calc.ore_time_to_max(79760, 5100, 705, 1300, 131.22, 11.18)
    assert ttm_balanced['bottleneck'] == 'starry'
    assert round(ttm_balanced['max_days'], 1) == 63.1

    # Loot/hr and Ranked medals formulas.
    lph = progression_calc.loot_per_hour(15, 5, 823_000, 600_000)
    assert round(lph / 1_000_000, 1) == 256.1
    assert progression_calc.ranked_medals(500, 300, 1000, 200) == 160.0
