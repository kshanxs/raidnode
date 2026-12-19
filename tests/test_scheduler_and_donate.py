"""Offline tests for scheduler status / rest checks and donation standby refill (no ADB, fake clocks)."""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

import donate
import scheduler
from control import BotControl, BotStopped

T0 = 1000.0


class FakeClock:
    """Stands in for the `time` module: sleep() advances time() instantly."""

    def __init__(self, start=T0):
        self.t = float(start)
        self.sleeps = []
        self.on_sleep = None

    def time(self):
        return self.t

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.t += seconds
        if self.on_sleep:
            self.on_sleep(self)


@pytest.fixture
def clock(monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr(scheduler, 'time', fake)
    return fake


@pytest.fixture(autouse=True)
def sched_env(monkeypatch):
    """Fresh scheduler state, the bot running, and adb.force_stop recorded instead of run."""
    monkeypatch.setattr(scheduler, '_state', {'next_break': None, 'session_start': T0,
                                              'mode': 'active', 'rest_deadline': None})
    monkeypatch.setattr(BotControl, 'running', True)
    stops = []
    monkeypatch.setattr(scheduler.adb, 'force_stop', lambda pkg: stops.append(pkg))
    return stops


def fixed_datetime(monkeypatch, when):
    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return when

    monkeypatch.setattr(scheduler, 'datetime', Fixed)


def at(hour, minute=0):
    when = datetime(2026, 12, 19, hour, minute)
    return when, when.timestamp()


HOURS_8_20 = {'SCHED_ACTIVE_HOURS_ENABLED': True, 'SCHED_START_HOUR': 8, 'SCHED_END_HOUR': 20}
HOURS_22_6 = {'SCHED_ACTIVE_HOURS_ENABLED': True, 'SCHED_START_HOUR': 22, 'SCHED_END_HOUR': 6}


# --- scheduler.status() ---------------------------------------------------------------------------

def test_status_active_hours_counts_down_to_end_of_window():
    now, wall = at(10)
    scheduler._state['session_start'] = wall - 125
    st = scheduler.status(HOURS_8_20, now=now, wall_now=wall)
    assert st == {
        'mode': 'active',
        'seconds_until_change': 10 * 3600,
        'next_break_at': None,
        'rest_deadline': None,
        'session_start': wall - 125,
        'uptime_seconds': 125,
        'active_hours_enabled': True,
        'breaks_enabled': False,
        'rest_check_enabled': False,
    }


def test_status_active_counts_down_to_next_break_when_sooner():
    now, wall = at(10)
    scheduler._state['next_break'] = wall + 600.5
    st = scheduler.status({**HOURS_8_20, 'SCHED_BREAKS_ENABLED': True}, now=now, wall_now=wall)
    assert st['mode'] == 'active'
    assert st['seconds_until_change'] == 600
    assert st['next_break_at'] == wall + 600.5
    assert st['breaks_enabled'] is True


def test_status_hides_stale_next_break_when_breaks_disabled():
    now, wall = at(10)
    scheduler._state['next_break'] = wall + 600
    st = scheduler.status(HOURS_8_20, now=now, wall_now=wall)
    assert st['next_break_at'] is None
    assert st['seconds_until_change'] == 10 * 3600


def test_status_off_hours_counts_down_to_start():
    now, wall = at(21, 30)
    st = scheduler.status(HOURS_8_20, now=now, wall_now=wall)
    assert st['mode'] == 'off_hours'
    assert st['seconds_until_change'] == int(10.5 * 3600)


@pytest.mark.parametrize('hour, mode, until_hours', [
    (23, 'active', 7),       # before midnight: active until 06:00
    (2, 'active', 4),        # after midnight: still active until 06:00
    (6, 'off_hours', 16),    # end hour itself is off
    (12, 'off_hours', 10),   # midday: off until 22:00
    (22, 'active', 8),       # start hour itself is on
])
def test_status_active_hours_wrapping_midnight(hour, mode, until_hours):
    now, wall = at(hour)
    st = scheduler.status(HOURS_22_6, now=now, wall_now=wall)
    assert st['mode'] == mode
    assert st['seconds_until_change'] == until_hours * 3600


def test_status_during_break_counts_down_to_rest_deadline():
    now, wall = at(10)
    scheduler._state.update(mode='break', rest_deadline=wall + 120.9)
    st = scheduler.status({'SCHED_BREAKS_ENABLED': True}, now=now, wall_now=wall)
    assert st['mode'] == 'break'
    assert st['seconds_until_change'] == 120
    assert st['rest_deadline'] == wall + 120.9


def test_status_during_off_hours_idle_reports_off_hours():
    now, wall = at(21)
    scheduler._state.update(mode='off_hours', rest_deadline=wall + 3600)
    st = scheduler.status(HOURS_8_20, now=now, wall_now=wall)
    assert st['mode'] == 'off_hours'
    assert st['seconds_until_change'] == 3600


def test_status_overdue_values_never_go_negative():
    now, wall = at(10)
    scheduler._state.update(mode='break', rest_deadline=wall - 50)
    assert scheduler.status({}, now=now, wall_now=wall)['seconds_until_change'] == 0
    scheduler._state.update(mode='active', rest_deadline=None, next_break=wall - 50, session_start=wall + 10)
    st = scheduler.status({'SCHED_BREAKS_ENABLED': True}, now=now, wall_now=wall)
    assert st['seconds_until_change'] == 0
    assert st['uptime_seconds'] == 0


@pytest.mark.parametrize('cfg', [
    {},
    None,
    'not a dict',
    {'SCHED_ACTIVE_HOURS_ENABLED': True, 'SCHED_START_HOUR': 'abc', 'SCHED_END_HOUR': None},
    {'SCHED_ACTIVE_HOURS_ENABLED': True, 'SCHED_START_HOUR': [], 'SCHED_END_HOUR': {}},
    {'SCHED_ACTIVE_HOURS_ENABLED': True, 'SCHED_START_HOUR': 7, 'SCHED_END_HOUR': 7},
])
def test_status_missing_or_invalid_config_is_always_active(cfg):
    now, wall = at(3)
    st = scheduler.status(cfg, now=now, wall_now=wall)
    assert st['mode'] == 'active'
    assert st['seconds_until_change'] == 0
    assert st['breaks_enabled'] is False
    assert st['rest_check_enabled'] is False


def test_status_invalid_start_hour_falls_back_to_midnight():
    now, wall = at(10)
    cfg = {'SCHED_ACTIVE_HOURS_ENABLED': True, 'SCHED_START_HOUR': 'x', 'SCHED_END_HOUR': 6}
    st = scheduler.status(cfg, now=now, wall_now=wall)
    assert st['mode'] == 'off_hours'
    assert st['seconds_until_change'] == 14 * 3600


def test_status_defaults_to_real_clock_and_reports_rest_check_flag():
    st = scheduler.status({'SCHED_RETURN_ON_WORK_DONE': 1})
    assert st['mode'] == 'active'
    assert st['rest_check_enabled'] is True
    assert isinstance(st['seconds_until_change'], int)
    assert isinstance(st['uptime_seconds'], int)


# --- scheduler._idle() ----------------------------------------------------------------------------

REST_ON = {'SCHED_RETURN_ON_WORK_DONE': True, 'SCHED_REST_CHECK_MINUTES': 5}


def recorder(clock):
    calls = []

    def callback():
        calls.append((clock.t, scheduler._state['rest_deadline'], scheduler._state['mode']))

    return calls, callback


def test_idle_rest_checks_keep_the_original_deadline(clock, sched_env):
    calls, callback = recorder(clock)
    assert scheduler._idle(1800, 'Taking a break', cfg=REST_ON, rest_callback=callback) is True
    deadline = T0 + 1800
    assert [c[0] for c in calls] == [T0 + 300, T0 + 600, T0 + 900, T0 + 1200, T0 + 1500]
    assert all(c[1] == deadline and c[2] == 'break' for c in calls)
    assert clock.t == deadline                               # rest ended exactly on time
    assert scheduler._state['mode'] == 'active'
    assert scheduler._state['rest_deadline'] is None
    assert len(sched_env) == 1 + len(calls)                  # CoC closed again after every check


def test_idle_skips_a_check_with_30_seconds_or_less_left(clock):
    calls, callback = recorder(clock)
    assert scheduler._idle(320, 'Taking a break', cfg=REST_ON, rest_callback=callback) is True
    assert calls == []
    assert clock.t == T0 + 320


@pytest.mark.parametrize('minutes, seconds, expected', [
    (1, 400, [T0 + 300]),                    # below the 5 minute floor
    (0, 2000, [T0 + 1800]),                  # 0 / falsy -> 30 minutes
    (None, 2000, [T0 + 1800]),
    ('abc', 2000, [T0 + 1800]),              # invalid -> 30 minutes
])
def test_idle_rest_check_interval_floor_and_defaults(clock, minutes, seconds, expected):
    calls, callback = recorder(clock)
    cfg = {'SCHED_RETURN_ON_WORK_DONE': True, 'SCHED_REST_CHECK_MINUTES': minutes}
    scheduler._idle(seconds, 'Taking a break', cfg=cfg, rest_callback=callback)
    assert [c[0] for c in calls] == expected


def test_idle_survives_a_failing_rest_callback(clock, capsys):
    calls = []

    def callback():
        calls.append(clock.t)
        if len(calls) == 1:
            raise RuntimeError('builder screen not found')

    assert scheduler._idle(900, 'Taking a break', cfg=REST_ON, rest_callback=callback) is True
    assert calls == [T0 + 300, T0 + 600]
    assert clock.t == T0 + 900
    assert 'Rest check failed (RuntimeError: builder screen not found)' in capsys.readouterr().out
    assert scheduler._state['mode'] == 'active'


def test_idle_stops_when_bot_is_stopped_by_rest_callback(clock):
    calls = []

    def callback():
        calls.append(clock.t)
        BotControl.running = False

    assert scheduler._idle(1800, 'Taking a break', cfg=REST_ON, rest_callback=callback) is False
    assert calls == [T0 + 300]
    assert clock.t < T0 + 310
    assert scheduler._state['mode'] == 'active'
    assert scheduler._state['rest_deadline'] is None


def test_idle_lets_bot_stopped_through_and_still_resets_state(clock):
    def callback():
        raise BotStopped()

    with pytest.raises(BotStopped):
        scheduler._idle(1800, 'Taking a break', mode='off_hours', cfg=REST_ON, rest_callback=callback)
    assert scheduler._state['mode'] == 'active'
    assert scheduler._state['rest_deadline'] is None


def test_idle_returns_false_when_already_stopped(clock):
    BotControl.running = False
    assert scheduler._idle(600, 'Taking a break') is False
    assert clock.sleeps == []
    assert scheduler._state['mode'] == 'active'


@pytest.mark.parametrize('cfg, has_callback', [
    ({'SCHED_RETURN_ON_WORK_DONE': False, 'SCHED_REST_CHECK_MINUTES': 5}, True),
    ({'SCHED_REST_CHECK_MINUTES': 5}, True),
    (None, True),
    (REST_ON, False),
])
def test_idle_without_rest_check_never_calls_back(clock, cfg, has_callback):
    calls, callback = recorder(clock)
    assert scheduler._idle(1800, 'Taking a break', cfg=cfg, rest_callback=callback if has_callback else None)
    assert calls == []
    assert clock.t == T0 + 1800


def test_idle_three_argument_call_is_unchanged(clock, sched_env):
    seen = []

    def pause():
        seen.append((scheduler._state['mode'], scheduler._state['rest_deadline']))

    assert scheduler._idle(60, 'Every storage is full', pause) is True
    assert seen and all(s == ('break', T0 + 60) for s in seen)
    assert max(clock.sleeps) <= 5.0
    assert clock.t == T0 + 60
    assert sched_env == [scheduler.COC_PACKAGE]
    assert scheduler._state['mode'] == 'active'


def test_idle_negative_seconds_does_not_wait(clock):
    assert scheduler._idle(-30, 'Taking a break') is True
    assert clock.t == T0


# --- scheduler.gate() -----------------------------------------------------------------------------

STATS = SimpleNamespace(total_attacks=0)


def test_gate_off_hours_runs_rest_checks_until_active_hours(clock, monkeypatch):
    fixed_datetime(monkeypatch, datetime(2026, 12, 19, 21, 0))
    calls, callback = recorder(clock)
    cfg = {**HOURS_8_20, 'SCHED_RETURN_ON_WORK_DONE': True, 'SCHED_REST_CHECK_MINUTES': 60}
    assert scheduler.gate(STATS, cfg, None, rest_callback=callback) == 'RECOVERY'
    deadline = T0 + 11 * 3600
    assert [c[0] for c in calls] == [T0 + k * 3600 for k in range(1, 11)]
    assert all(c[1] == deadline and c[2] == 'off_hours' for c in calls)
    assert clock.t == deadline
    assert scheduler._state['mode'] == 'active'
    assert scheduler._state['rest_deadline'] is None


def test_gate_break_runs_rest_checks_in_break_mode(clock):
    scheduler._state['next_break'] = T0 - 1
    calls, callback = recorder(clock)
    cfg = {'SCHED_BREAKS_ENABLED': True, 'SCHED_BREAK_LENGTH_MIN': 10, 'SCHED_BREAK_LENGTH_MAX': 10,
           'SCHED_BREAK_EVERY_MIN': 40, 'SCHED_BREAK_EVERY_MAX': 40, **REST_ON}
    assert scheduler.gate(STATS, cfg, rest_callback=callback) == 'RECOVERY'
    assert calls == [(T0 + 300, T0 + 600, 'break')]
    assert clock.t == T0 + 600
    assert scheduler._state['next_break'] == T0 + 40 * 60 + 600
    assert scheduler._state['mode'] == 'active'


def test_gate_returns_end_condition_when_stopped_during_rest(clock):
    scheduler._state['next_break'] = T0 - 1

    def callback():
        BotControl.running = False

    cfg = {'SCHED_BREAKS_ENABLED': True, 'SCHED_BREAK_LENGTH_MIN': 10, 'SCHED_BREAK_LENGTH_MAX': 10, **REST_ON}
    assert scheduler.gate(STATS, cfg, rest_callback=callback) == 'END_CONDITION'
    assert scheduler._state['mode'] == 'active'


def test_gate_three_argument_call_passes_mode_and_no_callback(clock, monkeypatch):
    fixed_datetime(monkeypatch, datetime(2026, 12, 19, 21, 0))
    seen = []

    def fake_idle(seconds, reason, pause_if_needed=None, **kwargs):
        seen.append((seconds, reason, pause_if_needed, kwargs))
        return True

    monkeypatch.setattr(scheduler, '_idle', fake_idle)
    pause = object()
    assert scheduler.gate(STATS, HOURS_8_20, pause) == 'RECOVERY'
    assert seen == [(11 * 3600, 'Outside active hours', pause,
                     {'mode': 'off_hours', 'cfg': HOURS_8_20, 'rest_callback': None})]


def test_gate_in_active_hours_without_breaks_carries_on(clock, monkeypatch):
    fixed_datetime(monkeypatch, datetime(2026, 12, 19, 10, 0))
    assert scheduler.gate(STATS, HOURS_8_20) is None
    assert clock.sleeps == []


# --- donate.needs_refill() / refill_complete() ----------------------------------------------------

REFILL = {'DONATE_STANDBY_REFILL': True}


@pytest.mark.parametrize('cfg', [{}, {'DONATE_STANDBY_REFILL': False}, {'DONATE_STANDBY_REFILL': 0}])
def test_refill_disabled_never_triggers(cfg):
    empty = {'elixir': 0, 'dark': 0}
    assert donate.needs_refill(cfg, empty) is None
    assert donate.refill_complete(cfg, empty) is True


@pytest.mark.parametrize('resources', [None, {}, {'elixir': None, 'dark': None}, {'gold': 0}])
def test_unknown_readings_never_trigger_refill(resources):
    assert donate.needs_refill(REFILL, resources) is None
    assert donate.refill_complete(REFILL, resources) is True


@pytest.mark.parametrize('resources, expected', [
    ({'elixir': 999_999, 'dark': 50_000}, 'elixir'),
    ({'elixir': 2_000_000, 'dark': 19_999}, 'dark'),
    ({'elixir': 0, 'dark': 0}, 'elixir'),
    ({'elixir': None, 'dark': 100}, 'dark'),
    ({'elixir': 1_000_000, 'dark': 20_000}, None),     # exactly at the minimum is not below it
    ({'elixir': 5_000_000, 'dark': 300_000}, None),
])
def test_needs_refill_uses_default_minimums(resources, expected):
    assert donate.needs_refill(REFILL, resources) == expected


def test_needs_refill_uses_configured_minimums():
    cfg = {**REFILL, 'DONATE_REFILL_MIN_ELIXIR': 3_000_000, 'DONATE_REFILL_MIN_DARK': 100_000}
    assert donate.needs_refill(cfg, {'elixir': 2_500_000, 'dark': 200_000}) == 'elixir'
    assert donate.needs_refill(cfg, {'elixir': 3_500_000, 'dark': 90_000}) == 'dark'


@pytest.mark.parametrize('resources, complete', [
    ({'elixir': 999_999}, False),               # below the minimum
    ({'elixir': 1_100_000}, False),             # in the band: no refill needed, but not complete
    ({'elixir': 1_249_999}, False),
    ({'elixir': 1_250_000}, True),              # 1.25x reached
    ({'dark': 24_999}, False),
    ({'dark': 25_000}, True),
    ({'elixir': 1_300_000, 'dark': 22_000}, False),
    ({'elixir': 1_300_000, 'dark': 26_000}, True),
    ({'elixir': None, 'dark': 26_000}, True),    # unknown elixir is ignored
])
def test_refill_complete_hysteresis_band(resources, complete):
    assert donate.refill_complete(REFILL, resources) is complete


def test_hysteresis_band_neither_starts_nor_ends_a_refill():
    band = {'elixir': 1_100_000, 'dark': 22_000}
    assert donate.needs_refill(REFILL, band) is None
    assert donate.refill_complete(REFILL, band) is False


@pytest.mark.parametrize('elixir_min, dark_min', [(0, 20_000), (-5, 20_000)])
def test_zero_or_negative_threshold_ignores_that_resource(elixir_min, dark_min):
    cfg = {**REFILL, 'DONATE_REFILL_MIN_ELIXIR': elixir_min, 'DONATE_REFILL_MIN_DARK': dark_min}
    assert donate.needs_refill(cfg, {'elixir': 0, 'dark': 30_000}) is None
    assert donate.refill_complete(cfg, {'elixir': 0, 'dark': 30_000}) is True
    assert donate.needs_refill(cfg, {'elixir': 0, 'dark': 10}) == 'dark'
    assert donate.refill_complete(cfg, {'elixir': 0, 'dark': 24_000}) is False


def test_both_thresholds_zero_disables_refill():
    cfg = {**REFILL, 'DONATE_REFILL_MIN_ELIXIR': 0, 'DONATE_REFILL_MIN_DARK': 0}
    assert donate.needs_refill(cfg, {'elixir': 0, 'dark': 0}) is None
    assert donate.refill_complete(cfg, {'elixir': 0, 'dark': 0}) is True


def test_invalid_threshold_falls_back_to_default():
    cfg = {**REFILL, 'DONATE_REFILL_MIN_ELIXIR': 'lots', 'DONATE_REFILL_MIN_DARK': None}
    assert donate.needs_refill(cfg, {'elixir': 999_999}) == 'elixir'
    assert donate.needs_refill(cfg, {'dark': 19_999}) == 'dark'


def test_standby_does_not_flap_around_the_threshold():
    farming, switches = False, 0
    for elixir in (900_000, 1_050_000, 980_000, 1_200_000, 1_260_000, 1_240_000, 1_010_000, 990_000):
        reading = {'elixir': elixir, 'dark': 50_000}
        if not farming and donate.needs_refill(REFILL, reading):
            farming, switches = True, switches + 1
        elif farming and donate.refill_complete(REFILL, reading):
            farming, switches = False, switches + 1
    assert switches == 3                           # start at 900k, stop at 1.26M, start again at 990k
    assert farming is True


# --- donate.run_only() poll jitter ----------------------------------------------------------------

class FakeVision:
    def grab(self):
        return np.zeros((900, 1600, 3), dtype=np.uint8)

    def match_template(self, screen, key, threshold=0.85, region=None):
        return key == 'chat_window'

    def is_home_village(self):
        return True


@pytest.mark.parametrize('poll, factor, expected', [(2, 0.85, 1.7), (2, 1.15, 2.3), (0.5, 0.85, 0.5)])
def test_run_only_jitters_the_poll_interval(monkeypatch, poll, factor, expected):
    fake = FakeClock()

    def stop_after_three(c):
        if len(c.sleeps) >= 3:
            BotControl.running = False

    fake.on_sleep = stop_after_three
    monkeypatch.setattr(donate, 'time', fake)
    factors = []
    monkeypatch.setattr(donate.random, 'uniform', lambda a, b: factors.append((a, b)) or factor)
    cfg = {'DONATE_REQUESTED': True, 'DONATE_ONLY_POLL_SECONDS': poll}
    assert donate.run_only(None, FakeVision(), cfg) is None
    assert factors == [(0.85, 1.15)] * 3
    assert fake.sleeps == pytest.approx([expected] * 3)
