"""Offline tests for the progression rules: wall fill threshold, upgrade builder reservation and the
Home <-> Builder Base switch on full storages. No ADB or emulator."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import builder_base
import upgrades
import walls


# ---------------------------------------------------------------- walls.wall_fill_threshold

@pytest.mark.parametrize("cfg", [None, {}, {"WALL_START_FILL_PERCENT": None}])
def test_wall_fill_threshold_defaults_to_existing_constant(cfg):
    assert walls.wall_fill_threshold(cfg) == walls.WALL_LOOT_BAR_READY_THRESHOLD == 0.9


def test_wall_fill_threshold_without_argument():
    assert walls.wall_fill_threshold() == 0.9


@pytest.mark.parametrize("value, expected", [
    (95, 0.95), ("95", 0.95), (75.5, 0.755), (50, 0.5), (100, 1.0), ("  80 ", 0.8),
])
def test_wall_fill_threshold_normal_values(value, expected):
    assert walls.wall_fill_threshold({"WALL_START_FILL_PERCENT": value}) == pytest.approx(expected)


@pytest.mark.parametrize("value, expected", [(10, 0.5), (0, 0.5), (-20, 0.5), (49.9, 0.5),
                                             (101, 1.0), (250, 1.0), ("1000", 1.0)])
def test_wall_fill_threshold_clamps_to_50_100(value, expected):
    assert walls.wall_fill_threshold({"WALL_START_FILL_PERCENT": value}) == expected


@pytest.mark.parametrize("value", ["", "abc", "90%", [], {}, object(), float("nan"), float("inf"), "nan"])
def test_wall_fill_threshold_invalid_values_fall_back_to_90(value):
    assert walls.wall_fill_threshold({"WALL_START_FILL_PERCENT": value}) == 0.9


def _run_home_walls(monkeypatch, ratio, cfg):
    """Run upgrade_walls on the home village with both storages at `ratio`; returns the resources a
    wall search started for."""
    searched = []
    monkeypatch.setattr(walls, "_no_walls_by_village", {})
    monkeypatch.setattr(walls, "_no_walls_until", 0.0)
    monkeypatch.setattr(walls, "close_home_menu_and_reset", lambda *_a, **_k: None)
    monkeypatch.setattr(walls, "find_wall_entry", lambda *_a, want=None, **_k: searched.append(want) or True)
    monkeypatch.setattr(walls, "perform_wall_upgrade_new_ui", lambda *_a, **_k: 1)
    monkeypatch.setattr(walls.time, "sleep", lambda *_a: None)
    vision = SimpleNamespace(get_loot_bar_fill_ratios=lambda: {"gold": ratio, "elixir": ratio})
    walls.upgrade_walls(object(), vision, cfg=cfg)
    return searched


def test_upgrade_walls_default_threshold_unchanged(monkeypatch):
    assert _run_home_walls(monkeypatch, 0.89, None) == []
    assert _run_home_walls(monkeypatch, 0.90, None) == ["gold", "elixir"]


def test_upgrade_walls_uses_configured_threshold(monkeypatch):
    assert _run_home_walls(monkeypatch, 0.92, {"WALL_START_FILL_PERCENT": 95}) == []
    assert _run_home_walls(monkeypatch, 0.96, {"WALL_START_FILL_PERCENT": 95}) == ["gold", "elixir"]
    assert _run_home_walls(monkeypatch, 0.71, {"WALL_START_FILL_PERCENT": 70}) == ["gold", "elixir"]


# ---------------------------------------------------------------- upgrades.effective_free_builders

@pytest.mark.parametrize("kind", ["builders", "bb_builders"])
def test_effective_free_builders_unreadable_counter_stays_none(kind):
    assert upgrades.effective_free_builders(None, {"AUTO_UPGRADE_PRIORITY": "walls"}, kind) is None


@pytest.mark.parametrize("cfg", [{}, None, {"AUTO_UPGRADE_PRIORITY": "none"}, {"AUTO_UPGRADE_PRIORITY": None},
                                 {"AUTO_UPGRADE_PRIORITY": "buildings"}, {"AUTO_UPGRADE_PRIORITY": "Buildings "}])
def test_effective_free_builders_no_priority_reserve(cfg):
    assert upgrades.effective_free_builders(3, cfg) == 3
    assert upgrades.effective_free_builders(0, cfg) == 0


@pytest.mark.parametrize("priority", ["walls", "heroes", " WALLS", "Heroes"])
def test_effective_free_builders_priority_keeps_last_builder(priority):
    cfg = {"AUTO_UPGRADE_PRIORITY": priority}
    assert upgrades.effective_free_builders(3, cfg) == 2
    assert upgrades.effective_free_builders(1, cfg) == 0
    assert upgrades.effective_free_builders(0, cfg) == 0


def test_effective_free_builders_priority_does_not_add_to_keep_builders():
    cfg = {"AUTO_UPGRADE_PRIORITY": "walls", "AUTO_UPGRADE_KEEP_BUILDERS": 2}
    assert upgrades.effective_free_builders(5, cfg) == 3          # max(2, 1), not 2 + 1
    cfg["AUTO_UPGRADE_KEEP_BUILDERS"] = 0
    assert upgrades.effective_free_builders(5, cfg) == 4


def test_effective_free_builders_keep_builders_without_priority():
    cfg = {"AUTO_UPGRADE_KEEP_BUILDERS": 2, "BB_KEEP_BUILDERS": 1}
    assert upgrades.effective_free_builders(5, cfg) == 3
    assert upgrades.effective_free_builders(5, cfg, "bb_builders") == 4


@pytest.mark.parametrize("priority", ["walls", "heroes", "buildings", "none"])
def test_effective_free_builders_bb_ignores_priority(priority):
    cfg = {"AUTO_UPGRADE_PRIORITY": priority, "AUTO_UPGRADE_KEEP_BUILDERS": 3}
    assert upgrades.effective_free_builders(2, cfg, "bb_builders") == 2
    cfg["BB_KEEP_BUILDERS"] = 1
    assert upgrades.effective_free_builders(2, cfg, "bb_builders") == 1


@pytest.mark.parametrize("free, cfg, kind", [
    (1, {"AUTO_UPGRADE_KEEP_BUILDERS": 5}, "builders"),
    (0, {"AUTO_UPGRADE_PRIORITY": "heroes"}, "builders"),
    (2, {"BB_KEEP_BUILDERS": 9}, "bb_builders"),
    (3, {"AUTO_UPGRADE_KEEP_BUILDERS": -4}, "builders"),
    (3, {"BB_KEEP_BUILDERS": -4}, "bb_builders"),
])
def test_effective_free_builders_never_negative_and_ignores_negative_reserve(free, cfg, kind):
    result = upgrades.effective_free_builders(free, cfg, kind)
    assert 0 <= result <= free


def _fake_vision(free):
    return SimpleNamespace(read_builders_free=lambda *_a: free)


def _record_run_tab(monkeypatch):
    calls = []
    monkeypatch.setattr(upgrades, "run_tab", lambda _v, _c, kind, free, _d: calls.append((kind, free)) or 1)
    monkeypatch.setattr(upgrades.planner, "note_home_screen", lambda *_a: None)
    monkeypatch.setattr(upgrades, "_state", {"next_run": {}, "skip_rows": set()})
    return calls


@pytest.mark.parametrize("priority, free, expected", [
    ("none", 1, [("builders", 1)]),
    ("buildings", 2, [("builders", 2)]),
    ("walls", 1, []),
    ("walls", 2, [("builders", 1)]),
    ("heroes", 3, [("builders", 2)]),
])
def test_run_uses_effective_free_builders(monkeypatch, priority, free, expected):
    calls = _record_run_tab(monkeypatch)
    cfg = {"AUTO_UPGRADE_BUILDINGS": True, "AUTO_UPGRADE_PRIORITY": priority}
    upgrades.run(_fake_vision(free), cfg)
    assert calls == expected
    if not expected:
        assert upgrades._state["next_run"]["builders"] > 0       # waits for the next interval


def test_run_bb_uses_bb_keep_builders_only(monkeypatch):
    calls = _record_run_tab(monkeypatch)
    cfg = {"BB_AUTO_UPGRADE": True, "AUTO_UPGRADE_PRIORITY": "walls", "BB_KEEP_BUILDERS": 1}
    upgrades.run_bb(_fake_vision(2), cfg)
    assert calls == [("bb_builders", 1)]


# ---------------------------------------------------------------- builder_base.should_switch_village

ON = {"BB_AUTO_SWITCH_ON_FULL": True}
FULL = {"gold": True, "elixir": True}
PART = {"gold": True, "elixir": False}


@pytest.mark.parametrize("cfg", [None, {}, {"BB_AUTO_SWITCH_ON_FULL": False}, {"BB_AUTO_SWITCH_ON_FULL": 0}])
@pytest.mark.parametrize("village, home_full, bb_full", [
    ("home", True, False), ("bb", False, True), ("bb", False, False),
])
def test_switch_disabled_never_switches(cfg, village, home_full, bb_full):
    assert builder_base.should_switch_village(cfg, village, home_full, bb_full) is None


def test_switch_home_to_bb_when_home_full():
    assert builder_base.should_switch_village(ON, "home", True, False) == "bb"
    assert builder_base.should_switch_village(ON, "home", False, False) is None
    assert builder_base.should_switch_village(ON, "home", False, True) is None


@pytest.mark.parametrize("farm_first", ["home", "bb"])
def test_switch_bb_to_home_when_bb_full(farm_first):
    cfg = {**ON, "BB_FARM_FIRST": farm_first}
    assert builder_base.should_switch_village(cfg, "bb", False, True) == "home"


@pytest.mark.parametrize("farm_first", ["home", None, "", "HOME", "anything", 7])
def test_switch_farm_first_home_returns_home_when_it_has_room(farm_first):
    cfg = {**ON, "BB_FARM_FIRST": farm_first}
    assert builder_base.should_switch_village(cfg, "bb", False, False) == "home"
    assert builder_base.should_switch_village(cfg, "bb", True, False) is None


@pytest.mark.parametrize("farm_first", ["bb", " BB "])
def test_switch_farm_first_bb_stays_on_bb_until_full(farm_first):
    cfg = {**ON, "BB_FARM_FIRST": farm_first}
    assert builder_base.should_switch_village(cfg, "bb", False, False) is None
    assert builder_base.should_switch_village(cfg, "bb", True, False) is None
    assert builder_base.should_switch_village(cfg, "home", False, False) is None


def test_switch_default_farm_first_is_home():
    assert builder_base.should_switch_village(ON, "bb", False, False) == "home"


@pytest.mark.parametrize("farm_first", ["home", "bb"])
@pytest.mark.parametrize("village", ["home", "bb"])
def test_switch_both_full_stays_put(farm_first, village):
    cfg = {**ON, "BB_FARM_FIRST": farm_first}
    assert builder_base.should_switch_village(cfg, village, True, True) is None
    assert builder_base.should_switch_village(cfg, village, FULL, FULL) is None


def test_switch_neither_full():
    assert builder_base.should_switch_village(ON, "home", False, False) is None
    assert builder_base.should_switch_village({**ON, "BB_FARM_FIRST": "bb"}, "bb", False, False) is None


def test_switch_dict_flags_need_every_resource_full():
    assert builder_base.should_switch_village(ON, "home", FULL, PART) == "bb"
    assert builder_base.should_switch_village(ON, "home", PART, PART) is None
    assert builder_base.should_switch_village(ON, "home", {}, False) is None          # empty dict: unknown
    assert builder_base.should_switch_village(ON, "home", {"gold": True, "elixir": None}, False) is None
    assert builder_base.should_switch_village(ON, "bb", PART, FULL) == "home"
    assert builder_base.should_switch_village(ON, "bb", FULL, FULL) is None


@pytest.mark.parametrize("village", ["home", "bb"])
def test_switch_unknown_flags_never_trigger(village):
    cfg = {**ON, "BB_FARM_FIRST": "bb"}
    assert builder_base.should_switch_village(cfg, village, None, None) is None
    assert builder_base.should_switch_village(cfg, "home", None, False) is None
    assert builder_base.should_switch_village(cfg, "bb", None, True) == "home"      # None counts as not full
    assert builder_base.should_switch_village(cfg, "home", True, None) == "bb"


def test_switch_no_flapping_across_a_round_trip():
    """Home full -> BB; on BB with home still full and BB not: stay; once BB fills: home; at home with
    BB full: stay."""
    village = "home"
    for home_full, bb_full, expected in [(True, False, "bb"), (True, False, None),
                                         (True, True, None), (False, True, "home"), (False, True, None)]:
        target = builder_base.should_switch_village(ON, village, home_full, bb_full)
        assert target == expected
        village = target or village


@pytest.mark.parametrize("village", ["", None, "Home", "builder", "BB", 0])
def test_switch_invalid_village_name(village):
    assert builder_base.should_switch_village(ON, village, True, False) is None
    assert builder_base.should_switch_village(ON, village, False, True) is None
