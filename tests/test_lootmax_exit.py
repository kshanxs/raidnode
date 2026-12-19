"""Offline tests for Lootmax marginal-yield early exit logic."""
from __future__ import annotations

from types import SimpleNamespace

from attack import lootmax


def test_never_exits_without_star():
    exit_now, reason = lootmax.should_exit_early(
        elapsed_s=20.0,
        stars=0,
        damage=55,
        target_damage=50,
        baseline_loot_per_s=5000.0,
        min_battle_s=10.0,
        loot_rate_per_s=0.0,
    )
    assert exit_now is False
    assert reason == ""


def test_exits_when_target_damage_and_star_reached():
    exit_now, reason = lootmax.should_exit_early(
        elapsed_s=8.0,
        stars=1,
        damage=55,
        target_damage=52,
    )
    assert exit_now is True
    assert reason == "55% and 1 star(s): loot taken"


def test_dynamic_exit_respects_min_battle_time():
    exit_now, reason = lootmax.should_exit_early(
        elapsed_s=5.0,
        stars=1,
        damage=42,
        target_damage=50,
        baseline_loot_per_s=5000.0,
        min_battle_s=10.0,
        loot_rate_per_s=100.0,
    )
    assert exit_now is False
    assert reason == ""


def test_dynamic_exit_triggers_when_yield_below_pace():
    exit_now, reason = lootmax.should_exit_early(
        elapsed_s=14.0,
        stars=1,
        damage=42,
        target_damage=50,
        baseline_loot_per_s=5000.0,
        min_battle_s=10.0,
        loot_rate_per_s=500.0,
    )
    assert exit_now is True
    assert reason == "yield 500/s below pace 5000/s at 14.0s (1 star)"


def test_dynamic_exit_disabled_when_baseline_missing():
    below_target, reason_low = lootmax.should_exit_early(
        elapsed_s=20.0,
        stars=1,
        damage=49,
        target_damage=50,
        baseline_loot_per_s=None,
        min_battle_s=10.0,
        loot_rate_per_s=0.0,
    )
    assert below_target is False
    assert reason_low == ""

    at_target, reason_hit = lootmax.should_exit_early(
        elapsed_s=20.0,
        stars=1,
        damage=50,
        target_damage=50,
        baseline_loot_per_s=None,
        min_battle_s=10.0,
        loot_rate_per_s=0.0,
    )
    assert at_target is True
    assert reason_hit == "50% and 1 star(s): loot taken"


def test_finish_dynamic_exit_and_fallback(monkeypatch, synthetic_frame):
    import battle_end
    from smart import economy, spend

    clock = {"t": 1000.0}
    ended: list[str] = []
    frame = synthetic_frame(1600, 900)

    def fake_time():
        return clock["t"]

    def fake_sleep(dt):
        clock["t"] += dt

    monkeypatch.setattr(lootmax.time, "time", fake_time)
    monkeypatch.setattr(lootmax.time, "sleep", fake_sleep)
    monkeypatch.setattr(battle_end, "read_damage", lambda _v, _s: 42)
    monkeypatch.setattr(battle_end, "count_stars", lambda _v, _s: 1)
    monkeypatch.setattr(battle_end, "_end_battle", lambda _v, reason: ended.append(reason))
    monkeypatch.setattr(spend, "full", lambda: {})

    loot_seq = iter([
        (500_000, 500_000, 0),  # initial at t=0 -> worth 1,000,000
        (499_500, 500_000, 0),  # +1.6s -> 999,500
        (499_000, 500_000, 0),  # +3.2s -> 999,000
        (498_500, 500_000, 0),  # +4.8s -> 998,500
        (498_000, 500_000, 0),  # +6.4s -> 998,000
        (497_500, 500_000, 0),  # +8.0s -> 997,500
        (497_000, 500_000, 0),  # +9.6s -> 997,000
        (496_500, 500_000, 0),  # +11.2s -> 996,500 (elapsed >= 10s, rate ~312/s < 5000/s)
    ])
    vision = SimpleNamespace(
        grab=lambda: frame,
        match_template=lambda _s, key, *_a, **_kw: (100, 650) if key == "battle_end_button" else None,
        is_battle_end=lambda: False,
        detect_loot=lambda: next(loot_seq),
    )
    monkeypatch.setattr(economy, "plan", lambda _cfg, _full: {"per_hour": 5000 * 3600, "weight": 60})

    lootmax._finish(
        vision,
        {"LOOTMAX_DYNAMIC_EXIT": True, "LOOTMAX_MIN_BATTLE_SECONDS": 10, "LOOTMAX_TARGET_DAMAGE": 50},
        human=False,
    )
    assert len(ended) == 1
    assert ended[0].startswith("yield ")
    assert "below pace 5000/s" in ended[0]

    # When detect_loot fails, _finish falls back to target damage + 1 star without crashing.
    ended.clear()
    clock["t"] = 2000.0
    broken_vision = SimpleNamespace(
        grab=lambda: frame,
        match_template=lambda _s, key, *_a, **_kw: (100, 650) if key == "battle_end_button" else None,
        is_battle_end=lambda: False,
        detect_loot=lambda: (_ for _ in ()).throw(RuntimeError("ocr unavailable")),
    )
    dmg_seq = iter([42, 52])
    monkeypatch.setattr(battle_end, "read_damage", lambda _v, _s: next(dmg_seq))
    lootmax._finish(
        broken_vision,
        {"LOOTMAX_DYNAMIC_EXIT": True, "LOOTMAX_MIN_BATTLE_SECONDS": 10, "LOOTMAX_TARGET_DAMAGE": 50},
        human=False,
    )
    assert ended == ["52% and 1 star(s): loot taken"]
