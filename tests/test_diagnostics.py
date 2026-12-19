"""Offline tests for device resolution/DPI checks, diagnostics and the support bundle."""
from __future__ import annotations

import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

import diagnostics
from crb import devices

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- parse_wm_output

def test_parse_physical_only():
    assert devices.parse_wm_output('Physical size: 1600x900\n', 'Physical density: 300\n') == {
        'width': 1600, 'height': 900, 'dpi': 300}


def test_parse_override_takes_precedence():
    size = 'Physical size: 1080x2400\nOverride size: 1600x900\n'
    density = 'Physical density: 440\nOverride density: 300\n'
    assert devices.parse_wm_output(size, density) == {'width': 1600, 'height': 900, 'dpi': 300}


def test_parse_override_listed_first_still_wins():
    assert devices.parse_wm_output('Override size: 1600x900\nPhysical size: 720x1280',
                                   'Override density: 300\nPhysical density: 320') == {
        'width': 1600, 'height': 900, 'dpi': 300}


@pytest.mark.parametrize(('size', 'density'), [
    ('', ''),
    (None, None),
    ('error: device offline', 'error: device offline'),
    ('Physical size: banana', 'Physical density: lots'),
    ('Physical size: 1600x', 'Physical density:'),
])
def test_parse_malformed_or_empty(size, density):
    assert devices.parse_wm_output(size, density) == {'width': None, 'height': None, 'dpi': None}


# ---------------------------------------------------------------- check_compatibility

def test_compat_matching():
    assert devices.check_compatibility(1600, 900, 300) == []


def test_compat_wrong_size():
    warnings = devices.check_compatibility(1920, 1080, 300)
    assert len(warnings) == 1
    assert '1920x1080' in warnings[0] and '1600x900' in warnings[0]


def test_compat_wrong_dpi():
    warnings = devices.check_compatibility(1600, 900, 240)
    assert len(warnings) == 1
    assert '240' in warnings[0] and '300' in warnings[0]


def test_compat_both_wrong():
    assert len(devices.check_compatibility(1280, 720, 160)) == 2


def test_compat_none_values():
    assert devices.check_compatibility(None, None, None) == []


# ---------------------------------------------------------------- probe_device

def _fake_run(outputs, calls):
    def run(args, timeout=8):
        calls.append(args)
        return outputs.get(args[-1], '')
    return run


def test_probe_device_good(monkeypatch):
    calls = []
    monkeypatch.setattr(devices, '_run', _fake_run(
        {'size': 'Physical size: 1600x900', 'density': 'Physical density: 300'}, calls))
    result = devices.probe_device('/x/adb', 'emulator-5554')
    assert result == {'serial': 'emulator-5554', 'width': 1600, 'height': 900, 'dpi': 300, 'warnings': []}
    assert calls == [['/x/adb', '-s', 'emulator-5554', 'shell', 'wm', 'size'],
                     ['/x/adb', '-s', 'emulator-5554', 'shell', 'wm', 'density']]


def test_probe_device_wrong_dpi(monkeypatch):
    monkeypatch.setattr(devices, '_run', _fake_run(
        {'size': 'Physical size: 1600x900', 'density': 'Physical density: 240'}, []))
    result = devices.probe_device('adb', '127.0.0.1:5555')
    assert result['dpi'] == 240
    assert len(result['warnings']) == 1


def test_probe_device_no_answer(monkeypatch):
    monkeypatch.setattr(devices, '_run', _fake_run({}, []))
    result = devices.probe_device('adb', 'gone')
    assert result['width'] is None and result['dpi'] is None
    assert result['warnings']


def test_probe_device_never_raises(monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError('adb exploded')
    monkeypatch.setattr(devices, '_run', boom)
    result = devices.probe_device('adb', 'x')
    assert result['serial'] == 'x'
    assert 'adb exploded' in result['warnings'][0]


# ---------------------------------------------------------------- redact_text

def test_redact_multiple_secrets():
    out = diagnostics.redact_text('token=abcd1234 pass=hunter22', ['abcd1234', 'hunter22'])
    assert out == 'token=<redacted> pass=<redacted>'


def test_redact_overlapping_longest_first():
    out = diagnostics.redact_text('key=secretvalue', ['secret', 'secretvalue'])
    assert out == 'key=<redacted>'
    assert 'value' not in out


def test_redact_ignores_short_and_non_strings():
    text = 'pin 123 and abc stay'
    assert diagnostics.redact_text(text, ['123', 'abc', '', None, 42]) == text


def test_redact_empty_text():
    assert diagnostics.redact_text('', ['abcd']) == ''


# ---------------------------------------------------------------- collect_diagnostics

def test_collect_diagnostics_shape():
    d = diagnostics.collect_diagnostics()
    assert set(d) == {'platform', 'dependencies', 'device', 'warnings'}
    assert set(d['platform']) == {'system', 'release', 'machine', 'python', 'headless_env'}
    assert set(d['dependencies']) == {'cv2', 'numpy', 'uiautomator2', 'PySide6', 'tesseract', 'scrcpy', 'adb'}
    assert all(isinstance(v, bool) for v in d['dependencies'].values())
    assert d['device'] is None
    assert isinstance(d['warnings'], list)
    assert d['dependencies']['numpy'] is True


def test_collect_diagnostics_hints_for_missing_tools(monkeypatch):
    monkeypatch.setattr(shutil, 'which', lambda _name: None)
    d = diagnostics.collect_diagnostics()
    assert d['dependencies']['adb'] is False and d['dependencies']['tesseract'] is False
    text = ' '.join(d['warnings'])
    assert 'adb' in text and 'tesseract' in text


def test_collect_diagnostics_with_device(monkeypatch):
    monkeypatch.setattr(devices, '_run', _fake_run(
        {'size': 'Physical size: 1920x1080', 'density': 'Physical density: 300'}, []))
    d = diagnostics.collect_diagnostics(adb_path='/x/adb', serial='emulator-5554')
    assert d['dependencies']['adb'] is True
    assert d['device']['width'] == 1920
    assert any('1920x1080' in w for w in d['warnings'])


def test_collect_diagnostics_headless_env(monkeypatch):
    monkeypatch.setenv('CRB_HEADLESS', '1')
    assert diagnostics.collect_diagnostics()['platform']['headless_env'] == '1'


# ---------------------------------------------------------------- build_support_bundle

def test_support_bundle_redacts_settings_and_log():
    settings = {'web_password': 'sup3rS3cret', 'telegram_token': '123456:ABCDEF', 'empty_secret': '',
                'serial': 'emulator-5554'}
    log = 'login with sup3rS3cret ok\nsent via 123456:ABCDEF\n'
    bundle = diagnostics.build_support_bundle(
        settings=settings, log_text=log, status={'running': True},
        ledger_summary='token 123456:ABCDEF used',
        secret_keys=('web_password', 'telegram_token', 'empty_secret', 'not_there'))

    assert bundle['settings'] == {'web_password': '<redacted>', 'telegram_token': '<redacted>',
                                  'empty_secret': '', 'serial': 'emulator-5554'}
    assert 'sup3rS3cret' not in bundle['log_tail'] and '123456:ABCDEF' not in bundle['log_tail']
    assert bundle['log_tail'].count('<redacted>') == 2
    assert bundle['ledger_summary'] == 'token <redacted> used'
    assert bundle['status'] == {'running': True}
    assert settings['web_password'] == 'sup3rS3cret'          # caller's dict is untouched
    assert datetime.fromisoformat(bundle['generated_at']).utcoffset().total_seconds() == 0
    assert set(bundle['diagnostics']) == {'platform', 'dependencies', 'device', 'warnings'}


def test_support_bundle_defaults():
    bundle = diagnostics.build_support_bundle()
    assert bundle['settings'] == {} and bundle['status'] == {}
    assert bundle['log_tail'] == '' and bundle['ledger_summary'] is None


def test_support_bundle_non_string_ledger_passes_through():
    ledger = {'gold': 100}
    assert diagnostics.build_support_bundle(ledger_summary=ledger)['ledger_summary'] == ledger


# ---------------------------------------------------------------- launcher

def test_bootstrap_sh_syntax():
    r = subprocess.run(['bash', '-n', str(ROOT / 'launcher' / 'bootstrap.sh')], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
