# scheduler.py - active hours, humanised breaks and end conditions (new module, Pro feature).
#
# Idea from MyBot PHMOD (IsSearchAttackEnabled / AddIdleTime / the PHMOD scheduler), re-implemented:
#   * active hours: the bot only plays between SCHED_START_HOUR and SCHED_END_HOUR (wraps midnight).
#   * breaks: after a random 40-90 min (configurable) of play, close CoC for a random 5-15 min.
#   * end conditions: stop the bot after N attacks, N hours, or once the gold / elixir / dark gained
#     in this session reach the targets.
# Outside active hours and during breaks CoC is closed (like a player putting the phone away);
# farming then returns 'RECOVERY', which relaunches the game and confirms the home village.
#   * status(): what the scheduler is doing now (active / break / off hours) and for how long, for the
#     dashboard.
#   * SCHED_RETURN_ON_WORK_DONE: during a rest, wake every SCHED_REST_CHECK_MINUTES to run the caller's
#     rest_callback (e.g. start builders that finished), then rest on until the original deadline.
import random
import time
from datetime import datetime, timedelta

import adb
from control import BotControl

COC_PACKAGE = 'com.supercell.clashofclans'

_state = {'next_break': None, 'session_start': time.time(), 'mode': 'active', 'rest_deadline': None}


def _log(msg):
    print(f'[SCHEDULE] {msg}')


def _range(cfg, low_key, high_key, low_default, high_default):
    low = int(cfg.get(low_key, low_default) or low_default)
    high = int(cfg.get(high_key, high_default) or high_default)
    return min(low, high), max(low, high)


def _as_int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _hours(cfg):
    """(start, end) of the active hours, 0-23; a missing or invalid hour falls back to the default."""
    return _as_int(cfg.get('SCHED_START_HOUR', 0), 0) % 24, _as_int(cfg.get('SCHED_END_HOUR', 24), 24) % 24


def in_active_hours(cfg, now=None):
    if not cfg.get('SCHED_ACTIVE_HOURS_ENABLED', False):
        return True
    now = now or datetime.now()
    start, end = _hours(cfg)
    if start == end:
        return True
    hour = now.hour
    return start <= hour < end if start < end else (hour >= start or hour < end)


def _seconds_until_hour(hour, now):
    target = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


def _seconds_until_active(cfg, now=None):
    return _seconds_until_hour(_hours(cfg)[0], now or datetime.now())


def status(cfg, now=None, wall_now=None):
    """What the scheduler is doing now, for the dashboard. Reads _state and changes nothing.

    `now` (a datetime) drives the active-hours check and defaults to `wall_now` (epoch seconds, default
    time.time()). seconds_until_change is 0 when no change is scheduled."""
    cfg = cfg if hasattr(cfg, 'get') else {}
    wall_now = time.time() if wall_now is None else float(wall_now)
    if not isinstance(now, datetime):
        now = datetime.fromtimestamp(wall_now)
    hours_on = bool(cfg.get('SCHED_ACTIVE_HOURS_ENABLED', False))
    breaks_on = bool(cfg.get('SCHED_BREAKS_ENABLED', False))
    next_break = _state.get('next_break') if breaks_on else None
    rest_deadline = _state.get('rest_deadline')
    session_start = _state.get('session_start') or wall_now
    if rest_deadline is not None:                    # _idle is running: its deadline is the next change
        mode = 'off_hours' if _state.get('mode') == 'off_hours' else 'break'
        until = rest_deadline - wall_now
    elif not in_active_hours(cfg, now):
        mode, until = 'off_hours', _seconds_until_active(cfg, now)
    else:
        mode, changes = 'active', []
        start, end = _hours(cfg)
        if hours_on and start != end:
            changes.append(_seconds_until_hour(end, now))
        if next_break is not None:
            changes.append(next_break - wall_now)
        until = min(changes) if changes else 0
    return {
        'mode': mode,
        'seconds_until_change': int(max(0.0, until)),
        'next_break_at': next_break,
        'rest_deadline': rest_deadline,
        'session_start': session_start,
        'uptime_seconds': int(max(0.0, wall_now - session_start)),
        'active_hours_enabled': hours_on,
        'breaks_enabled': breaks_on,
        'rest_check_enabled': bool(cfg.get('SCHED_RETURN_ON_WORK_DONE', False)),
    }


def end_condition(stats, cfg):
    """Reason string when an end condition is met, else None."""
    if not cfg.get('END_CONDITIONS_ENABLED', False):
        return None
    attacks = int(cfg.get('END_AFTER_ATTACKS', 0) or 0)
    if attacks and getattr(stats, 'total_attacks', 0) >= attacks:
        return f'{attacks} attacks done'
    hours = float(cfg.get('END_AFTER_HOURS', 0) or 0)
    if hours and time.time() - _state['session_start'] >= hours * 3600:
        return f'{hours:g} hours played'
    for key, attr, label in (('END_AFTER_GOLD', 'gold_gained', 'gold'),
                             ('END_AFTER_ELIXIR', 'elixir_gained', 'elixir'),
                             ('END_AFTER_DARK', 'dark_gained', 'dark elixir')):
        target = int(cfg.get(key, 0) or 0)
        if target and getattr(stats, attr, 0) >= target:
            return f'{target:,} {label} gained'
    return None


def _schedule_next_break(cfg):
    low, high = _range(cfg, 'SCHED_BREAK_EVERY_MIN', 'SCHED_BREAK_EVERY_MAX', 40, 90)
    _state['next_break'] = time.time() + 60 * random.uniform(low, high)


def _close_coc():
    try:
        adb.force_stop(COC_PACKAGE)
    except Exception as e:
        _log(f'Could not close CoC ({e.__class__.__name__}: {e})')


def _rest_check_seconds(cfg, rest_callback):
    """Seconds between rest checks, or None when SCHED_RETURN_ON_WORK_DONE is off or there is no callback."""
    if not (cfg and cfg.get('SCHED_RETURN_ON_WORK_DONE', False) and callable(rest_callback)):
        return None
    return max(5, _as_int(cfg.get('SCHED_REST_CHECK_MINUTES', 30) or 30, 30)) * 60


def _idle(seconds, reason, pause_if_needed=None, mode='break', cfg=None, rest_callback=None):
    """Close CoC and wait; returns False when the bot was stopped meanwhile.

    With SCHED_RETURN_ON_WORK_DONE on, rest_callback runs every SCHED_REST_CHECK_MINUTES (at least 5)
    while more than 30 s of rest is left; CoC is closed again after it, and the rest still ends at the
    original deadline."""
    seconds = max(0.0, float(seconds))
    resume = datetime.now() + timedelta(seconds=seconds)
    _log(f'{reason}: closing Clash of Clans until {resume:%H:%M}')
    _close_coc()
    deadline = time.time() + seconds
    check_every = _rest_check_seconds(cfg, rest_callback)
    next_check = time.time() + check_every if check_every else None
    _state['mode'] = mode
    _state['rest_deadline'] = deadline
    try:
        while time.time() < deadline:
            if not BotControl.running:
                return False
            if callable(pause_if_needed):
                pause_if_needed()
            if next_check is not None and time.time() >= next_check:
                if deadline - time.time() > 30:
                    try:
                        rest_callback()
                    except Exception as e:
                        _log(f'Rest check failed ({e.__class__.__name__}: {e})')
                    _close_coc()
                next_check = time.time() + check_every
                continue
            time.sleep(min(5.0, max(0.0, deadline - time.time())))
    finally:
        _state['mode'] = 'active'
        _state['rest_deadline'] = None
    _log('Resuming')
    return True


def gate(stats, cfg, pause_if_needed=None, rest_callback=None):
    """Call on the home village before starting tasks.

    Returns None to carry on, 'END_CONDITION' to stop the bot, or 'RECOVERY' after an idle period
    (CoC was closed and has to be relaunched)."""
    reason = end_condition(stats, cfg)
    if reason:
        _log(f'End condition reached: {reason}')
        return 'END_CONDITION'
    if not in_active_hours(cfg):
        wait = _seconds_until_active(cfg)
        ok = _idle(wait, 'Outside active hours', pause_if_needed, mode='off_hours', cfg=cfg,
                   rest_callback=rest_callback)
        return 'RECOVERY' if ok else 'END_CONDITION'
    if cfg.get('SCHED_BREAKS_ENABLED', False):
        if _state['next_break'] is None:
            _schedule_next_break(cfg)
        elif time.time() >= _state['next_break']:
            low, high = _range(cfg, 'SCHED_BREAK_LENGTH_MIN', 'SCHED_BREAK_LENGTH_MAX', 5, 15)
            length = 60 * random.uniform(low, high)
            _schedule_next_break(cfg)
            _state['next_break'] += length
            ok = _idle(length, 'Taking a break', pause_if_needed, mode='break', cfg=cfg, rest_callback=rest_callback)
            return 'RECOVERY' if ok else 'END_CONDITION'
    return None
