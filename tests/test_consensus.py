"""Offline unit tests for multi-frame OCR consensus guard."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from smart.consensus import (
    consensus_frames,
    read_resources_consensus,
    read_with_consensus,
)


def _seq_reader(values):
    it = iter(values)
    return lambda _frame: next(it)


def test_consensus_returns_majority_value():
    grabs = 0

    def grab():
        nonlocal grabs
        grabs += 1
        return f'frame-{grabs}'

    result = read_with_consensus(
        grab,
        _seq_reader([100, 100000, 100]),
        frames=3,
        min_agree=2,
        sleep_s=0.0,
    )
    assert result == 100
    assert grabs == 3


def test_consensus_rejects_all_disagreeing_frames():
    result = read_with_consensus(
        lambda: 'frame',
        _seq_reader([100, 200, 300]),
        frames=3,
        min_agree=2,
        sleep_s=0.0,
    )
    assert result is None


def test_consensus_ignores_none_frames_when_enough_agree():
    result = read_with_consensus(
        lambda: 'frame',
        _seq_reader([None, 500, 500]),
        frames=3,
        min_agree=2,
        sleep_s=0.0,
    )
    assert result == 500


def test_consensus_single_frame_passthrough():
    grabs = 0

    def grab():
        nonlocal grabs
        grabs += 1
        return 'single'

    result = read_with_consensus(
        grab,
        lambda frame: 42 if frame == 'single' else 0,
        frames=1,
        min_agree=1,
        sleep_s=5.0,
    )
    assert result == 42
    assert grabs == 1


def test_consensus_relative_tolerance():
    # 1000 and 1020 are within 5% (diff 20 <= 1020 * 0.05 = 51); median is int 1010
    result = read_with_consensus(
        lambda: 'frame',
        _seq_reader([1000, 50000, 1020]),
        frames=3,
        min_agree=2,
        max_rel_diff=0.05,
        sleep_s=0.0,
    )
    assert result == 1010
    assert isinstance(result, int)

    # Disagreement outside 5% relative tolerance -> None
    disagreed = read_with_consensus(
        lambda: 'frame',
        _seq_reader([1000, 1200, 1500]),
        frames=3,
        min_agree=2,
        max_rel_diff=0.05,
        sleep_s=0.0,
    )
    assert disagreed is None


def test_resources_consensus_filters_single_spike():
    result = read_resources_consensus(
        lambda: 'frame',
        _seq_reader([
            (1000, 2000, 50),
            (100000, 2000, 50),
            (1000, 2000, 50),
        ]),
        frames=3,
        min_agree=2,
        sleep_s=0.0,
    )
    assert result == (1000, 2000, 50)


def test_resources_consensus_returns_none_on_disagreement():
    result = read_resources_consensus(
        lambda: 'frame',
        _seq_reader([
            (1000, 2000, 50),
            (2000, 2000, 50),
            (3000, 2000, 50),
        ]),
        frames=3,
        min_agree=2,
        sleep_s=0.0,
    )
    assert result is None


def test_resources_consensus_ignores_none_and_malformed_tuples():
    result = read_resources_consensus(
        lambda: 'frame',
        _seq_reader([
            None,
            (1000, 2000),
            (1000, None, 50),
            (1000, 2000, 50),
            (1000, 2000, 50),
        ]),
        frames=5,
        min_agree=2,
        sleep_s=0.0,
    )
    assert result == (1000, 2000, 50)


def test_consensus_frames_clamping_and_defaults():
    assert consensus_frames(None) == 1
    assert consensus_frames({}) == 1
    assert consensus_frames({'SMART_OCR_CONSENSUS_FRAMES': 0}) == 1
    assert consensus_frames({'SMART_OCR_CONSENSUS_FRAMES': -3}) == 1
    assert consensus_frames({'SMART_OCR_CONSENSUS_FRAMES': 3}) == 3
    assert consensus_frames({'SMART_OCR_CONSENSUS_FRAMES': '4'}) == 4
    assert consensus_frames({'SMART_OCR_CONSENSUS_FRAMES': 99}) == 5
    assert consensus_frames({'SMART_OCR_CONSENSUS_FRAMES': 'bad'}) == 1
    assert consensus_frames({'SMART_OCR_CONSENSUS_FRAMES': False}) == 1


def test_walls_consensus_aborts_without_tapping_on_disagreement(monkeypatch, capsys):
    import walls

    taps = []
    monkeypatch.setattr(walls, 'click_point_raw', lambda _dev, pt: taps.append(pt))
    monkeypatch.setattr(walls, '_ui_upgrade_buttons', lambda _v, _s: {'gold': (500, 600, 440, 570, 0.9)})
    monkeypatch.setattr(walls, '_ui_find', lambda _v, _s, _k: [])
    monkeypatch.setattr(walls.time, 'sleep', lambda _s: None)

    # Initial check + while-loop guard return False; next two consensus grabs disagree (True vs False).
    red_seq = iter([False, False, True, False])
    monkeypatch.setattr(walls, '_ui_cost_red', lambda _v, _hit, _s=None: next(red_seq))

    dummy_frame = np.zeros((900, 1600, 3), dtype=np.uint8)
    vision = SimpleNamespace(grab=lambda: dummy_frame, match_template=lambda *_a, **_kw: None)

    res = walls.perform_wall_upgrade_new_ui(
        dev=None,
        vision=vision,
        stats=None,
        use_gold=True,
        use_elixir=False,
        dry_run=False,
        cfg={'SMART_OCR_CONSENSUS_FRAMES': 2},
    )
    assert res == 'aborted'
    assert taps == []
    assert 'disagreed' in capsys.readouterr().out


def test_upgrades_consensus_closes_without_tapping_on_disagreement(monkeypatch):
    import upgrades

    taps = []
    closed = []
    monkeypatch.setattr(upgrades, 'tap', lambda x, y: taps.append((x, y)))
    monkeypatch.setattr(upgrades, '_close_window', lambda _v: closed.append(True))
    monkeypatch.setattr(upgrades, '_signature', lambda _s, _c: b'sig')
    monkeypatch.setattr(upgrades.time, 'sleep', lambda _s: None)
    monkeypatch.setattr(upgrades.planner, 'block_hero_upgrade', lambda *_a, **_kw: False)

    # Frame 1 -> (1200, 780), Frame 2 -> None -> disagreement under frames=2, min_agree=2
    confirm_seq = iter([(1200, 780), None])
    monkeypatch.setattr(upgrades, '_green_confirm', lambda _v, _f: next(confirm_seq))

    dummy_frame = np.zeros((900, 1600, 3), dtype=np.uint8)
    vision = SimpleNamespace(
        grab=lambda: dummy_frame,
        match_template=lambda *_a, **_kw: (1400, 70),
    )

    ok = upgrades._try_card(
        vision=vision,
        screen=dummy_frame,
        card=(100, 180),
        kind='builders',
        dry_run=False,
        cfg={'SMART_OCR_CONSENSUS_FRAMES': 2},
    )
    assert ok is False
    assert closed == [True]
    # Only the initial card tap happened; Confirm (1200, 780) was never tapped.
    assert (1200, 780) not in taps


def test_walls_dry_run_preserved_when_consensus_disabled(monkeypatch):
    import walls

    taps = []
    monkeypatch.setattr(walls, 'click_point_raw', lambda _dev, pt: taps.append(pt))
    monkeypatch.setattr(walls, '_ui_upgrade_buttons', lambda _v, _s: {'gold': (500, 600, 440, 570, 0.9)})
    monkeypatch.setattr(walls, '_ui_find', lambda _v, _s, _k: [])
    monkeypatch.setattr(walls, '_ui_cost_red', lambda _v, _hit, _s=None: False)

    dummy_frame = np.zeros((900, 1600, 3), dtype=np.uint8)
    vision = SimpleNamespace(grab=lambda: dummy_frame, match_template=lambda *_a, **_kw: None)

    res = walls.perform_wall_upgrade_new_ui(
        dev=None,
        vision=vision,
        stats=None,
        use_gold=True,
        use_elixir=False,
        dry_run=True,
        cfg={},
    )
    assert res == 1
    assert taps == []


def test_upgrades_dry_run_preserved_when_consensus_disabled(monkeypatch):
    import upgrades

    taps = []
    closed = []
    monkeypatch.setattr(upgrades, 'tap', lambda x, y: taps.append((x, y)))
    monkeypatch.setattr(upgrades, '_close_window', lambda _v: closed.append(True))
    monkeypatch.setattr(upgrades, '_signature', lambda _s, _c: b'sig')
    monkeypatch.setattr(upgrades.time, 'sleep', lambda _s: None)
    monkeypatch.setattr(upgrades.planner, 'block_hero_upgrade', lambda *_a, **_kw: False)
    monkeypatch.setattr(upgrades, '_green_confirm', lambda _v, _f: (1200, 780))

    dummy_frame = np.zeros((900, 1600, 3), dtype=np.uint8)
    vision = SimpleNamespace(
        grab=lambda: dummy_frame,
        match_template=lambda *_a, **_kw: (1400, 70),
    )

    ok = upgrades._try_card(
        vision=vision,
        screen=dummy_frame,
        card=(100, 180),
        kind='builders',
        dry_run=True,
        cfg={},
    )
    assert ok is True
    assert closed == [True]
    assert (1200, 780) not in taps

