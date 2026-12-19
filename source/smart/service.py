# smart/service.py - what the remote controls (Telegram, web dashboard) are allowed to do.
#
# The window registers a Controller; remote.py and webdash.py only ever talk to this object, so
# they have exactly the same powers as the buttons in the app: start, pause, resume, stop, look.
import math
import time

SECRET_KEYS = ('SMART_WEB_PASSWORD', 'SMART_TELEGRAM_TOKEN', 'SMART_DISCORD_WEBHOOK', 'SMART_NTFY_URL')


class BotRunningError(RuntimeError):
    """Raised when attempting to modify settings while the bot is running."""


class Controller:
    """Filled in by the window (crb/window.py). Every callable is safe to call from any thread."""
    start = stop = pause = resume = None      # callables() -> None
    get_cfg = None                            # callable() -> settings dict
    is_running = None                         # callable() -> bool
    set_setting = None                        # callable(key, value) -> stored value
    get_catalog = None                        # optional callable() -> sequence of setting dicts


controller = Controller()


def _raw_catalog():
    if callable(controller.get_catalog):
        return list(controller.get_catalog())
    from crb.settings_catalog import SETTINGS
    return list(SETTINGS)


def _catalog_by_key():
    return {entry['key']: entry for entry in _raw_catalog()}


def _json_safe(value):
    if isinstance(value, tuple):
        return [_json_safe(v) for v in value]
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    return value


def list_catalog():
    """Return grouped settings metadata as JSON-safe dicts without exposing secret values."""
    try:
        from crb.schema import TITLES
    except Exception:
        TITLES = {}
    groups = {}
    for entry in _raw_catalog():
        key = entry['key']
        is_secret = key in SECRET_KEYS
        section = entry.get('old_section') or entry.get('section') or 'Other'
        item = {
            'key': key,
            'title': TITLES.get(key, entry.get('label', key)),
            'label': entry.get('label', key),
            'kind': entry.get('kind', 'text'),
            'default': None if is_secret else _json_safe(entry.get('default')),
            'min': entry.get('min'),
            'max': entry.get('max'),
            'step': entry.get('step'),
            'choices': _json_safe(entry.get('choices')),
            'scope': entry.get('scope', 'profile'),
            'section': section,
            'help': entry.get('help', ''),
            'depends_on': _json_safe(entry.get('depends_on')),
            'secret': is_secret,
        }
        groups.setdefault(section, []).append(item)
    return groups


def get_settings(mask_secrets=True):
    """Return current config dict with secret keys masked as {'set': bool}."""
    raw = dict(cfg() or {})
    out = {}
    for entry in _raw_catalog():
        k = entry['key']
        if k not in raw:
            out[k] = entry.get('default')
    out.update(raw)
    if mask_secrets:
        for k in SECRET_KEYS:
            out[k] = {'set': bool(out.get(k))}
    return out


def validate_setting(key, value):
    """Validate and coerce `value` for `key` against the settings catalog."""
    catalog = _catalog_by_key()
    if key not in catalog:
        raise KeyError(f'Unknown setting: {key}')
    meta = catalog[key]
    kind = meta.get('kind', 'text')

    if kind == 'bool':
        if not isinstance(value, bool):
            raise ValueError(f'{key} must be a boolean')
        return value

    if kind == 'int':
        if isinstance(value, (bool, float)):
            raise ValueError(f'{key} must be an integer')
        if isinstance(value, str):
            s = value.strip()
            if not s or (s[0] in '+-' and not s[1:].isdigit()) or (s[0] not in '+-' and not s.isdigit()):
                raise ValueError(f'{key} must be an integer')
            value = int(s)
        elif not isinstance(value, int):
            raise ValueError(f'{key} must be an integer')
        if meta.get('min') is not None and value < meta['min']:
            raise ValueError(f'{key} must be >= {meta["min"]}')
        if meta.get('max') is not None and value > meta['max']:
            raise ValueError(f'{key} must be <= {meta["max"]}')
        return value

    if kind == 'float':
        if isinstance(value, bool):
            raise ValueError(f'{key} must be a number')
        if isinstance(value, (int, float)):
            num = float(value)
        elif isinstance(value, str):
            try:
                num = float(value.strip())
            except ValueError as exc:
                raise ValueError(f'{key} must be a number') from exc
        else:
            raise ValueError(f'{key} must be a number')
        if not math.isfinite(num):
            raise ValueError(f'{key} must be a finite number')
        if meta.get('min') is not None and num < meta['min']:
            raise ValueError(f'{key} must be >= {meta["min"]}')
        if meta.get('max') is not None and num > meta['max']:
            raise ValueError(f'{key} must be <= {meta["max"]}')
        return round(num, 2)

    if kind == 'choice':
        choices = meta.get('choices')
        if choices:
            allowed = [c[0] if isinstance(c, (list, tuple)) else c for c in choices]
            matched = [a for a in allowed if type(a) is type(value) and a == value]
            if not matched:
                raise ValueError(f'{key} must be one of {allowed}')
            return matched[0]
        if value is not None and not isinstance(value, str):
            raise ValueError(f'{key} must be a string or null')
        return value.strip() if isinstance(value, str) else None

    if kind == 'text':
        if not isinstance(value, str):
            raise ValueError(f'{key} must be a string')
        cleaned = value.strip()
        if key == 'EMULATOR_PORT' and not cleaned.isdigit():
            raise ValueError('EMULATOR_PORT must contain digits only')
        return cleaned

    return value


def set_setting(key, value):
    """Validate and apply a setting update via controller.set_setting."""
    if status()['running']:
        raise BotRunningError('Cannot change settings while the bot is running.')
    coerced = validate_setting(key, value)
    if not callable(controller.set_setting):
        raise RuntimeError('settings controller unavailable')
    res = controller.set_setting(key, coerced)
    return coerced if res is None else res


def cfg():
    try:
        return controller.get_cfg() if controller.get_cfg else {}
    except Exception:
        return {}


def status():
    """Plain dict describing the bot right now."""
    from control import BotControl
    out = {'running': bool(controller.is_running and controller.is_running()),
           'paused': bool(BotControl.paused), 'backing_off_seconds': 0}
    if BotControl.hold_until:
        out['backing_off_seconds'] = max(0, int(BotControl.hold_until - time.time()))
    try:
        import main
        stats = getattr(main, 'GLOBAL_STATS', None) or getattr(BotControl.worker, 'stats', None)
    except Exception:
        stats = None
    if stats is not None:
        out.update(attacks=stats.total_attacks, gold=stats.gold_gained, elixir=stats.elixir_gained,
                   dark=stats.dark_gained, elapsed=stats.elapsed_hhmmss(),
                   stars=[stats.stars_0, stats.stars_1, stats.stars_2, stats.stars_3])
    return out


def status_text():
    s = status()
    state = 'stopped'
    if s['running']:
        state = 'paused' if s['paused'] else 'running'
        if s['backing_off_seconds']:
            state = f"backing off for {s['backing_off_seconds'] // 60 + 1} more minute(s)"
    lines = [f'Bot is {state}.']
    if 'attacks' in s:
        lines.append(f"This session: {s['attacks']} attack(s) in {s['elapsed']}, "
                     f"{s['gold']:,} gold, {s['elixir']:,} elixir, {s['dark']:,} dark.")
    return '\n'.join(lines)


def screenshot_png():
    """PNG bytes of the emulator screen, or None."""
    try:
        import cv2
        import adb
        frame = adb.screenshot()
        if frame is None:
            return None
        ok, buf = cv2.imencode('.png', frame)
        return buf.tobytes() if ok else None
    except Exception:
        return None


def log_tail(lines=60):
    try:
        from control import BotControl
        path = getattr(BotControl.worker, 'log_path', None)
        if not path:
            return ''
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            return ''.join(f.readlines()[-lines:])
    except Exception:
        return ''


def back_off(minutes):
    """Leave the village alone for `minutes` (the bot keeps its place and carries on afterwards)."""
    from control import BotControl
    minutes = max(0.0, min(float(minutes), 24 * 60))
    BotControl.hold_until = time.time() + minutes * 60 if minutes else 0.0
    return minutes


def pause_for_user(minutes=20):
    """Back off for `minutes` and pause the bot if it is currently running."""
    applied = back_off(minutes)
    if status()['running']:
        do('pause')
    return applied


def resume_from_user():
    """Clear any active hold and resume the bot if it is paused."""
    from control import BotControl
    BotControl.hold_until = 0.0
    if BotControl.paused:
        do('resume')
    return True


def do(action):
    fn = getattr(controller, action, None)
    if action not in ('start', 'stop', 'pause', 'resume') or not callable(fn):
        return False
    fn()
    return True
