# diagnostics.py - offline environment checks and a secret-free support bundle.
#
# Everything here runs without network access and without importing the heavy libraries it
# checks for, so it is safe to call from the GUI, the web dashboard or a headless server.
import importlib.util
import os
import platform
import shutil
from datetime import datetime, timezone

from crb import devices

REDACTED = '<redacted>'
_PY_MODULES = ('cv2', 'numpy', 'uiautomator2', 'PySide6')


def redact_text(text, secrets):
    """`text` with every secret string (4+ characters) replaced by '<redacted>'.

    Longer secrets go first, so a secret that contains a shorter one is never half-replaced.
    """
    if not text:
        return text
    usable = {s for s in secrets or () if isinstance(s, str) and len(s) >= 4}
    for secret in sorted(usable, key=len, reverse=True):
        text = text.replace(secret, REDACTED)
    return text


def _has_module(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def collect_diagnostics(adb_path=None, serial=None):
    """Platform, dependency and (optionally) device facts, plus warnings a user can act on."""
    deps = {name: _has_module(name) for name in _PY_MODULES}
    deps['tesseract'] = bool(shutil.which('tesseract'))
    deps['scrcpy'] = bool(shutil.which('scrcpy'))
    deps['adb'] = bool(adb_path or shutil.which('adb'))

    device = devices.probe_device(adb_path, serial) if adb_path and serial else None

    warnings = list(device['warnings']) if device else []
    if not deps['adb']:
        warnings.append('adb was not found. Start RaidNode with its launcher to download it, '
                        'or install Android platform-tools.')
    if not deps['tesseract']:
        warnings.append('tesseract was not found; text reading (OCR) will not work. '
                        'Install it with your package manager (e.g. brew/apt install tesseract).')
    for name in ('cv2', 'numpy', 'uiautomator2'):
        if not deps[name]:
            warnings.append(f'Python library {name} is missing; run the launcher with --repair.')

    return {
        'platform': {
            'system': platform.system(),
            'release': platform.release(),
            'machine': platform.machine(),
            'python': platform.python_version(),
            'headless_env': os.environ.get('CRB_HEADLESS', ''),
        },
        'dependencies': deps,
        'device': device,
        'warnings': warnings,
    }


def build_support_bundle(settings=None, log_text='', status=None, ledger_summary=None, secret_keys=(),
                         adb_path=None, serial=None):
    """A dict a user can attach to a bug report, with the values of `secret_keys` removed everywhere."""
    settings = dict(settings or {})
    secrets = [settings[k] for k in secret_keys if isinstance(settings.get(k), str)]
    for k in secret_keys:
        if settings.get(k):
            settings[k] = REDACTED
    if isinstance(ledger_summary, str):
        ledger_summary = redact_text(ledger_summary, secrets)
    return {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'diagnostics': collect_diagnostics(adb_path=adb_path, serial=serial),
        'status': status or {},
        'settings': settings,
        'ledger_summary': ledger_summary,
        'log_tail': redact_text(log_text or '', secrets),
    }
