"""Offline unit tests for headless/homelab environment variable overrides."""
from __future__ import annotations

import importlib
import os
import sys
import threading
import types

import pytest

from updates import client


@pytest.fixture
def run_bot_module(monkeypatch):
    """Import runtime.run_bot while isolating cwd and excepthook side effects."""
    orig_cwd = os.getcwd()
    orig_excepthook = sys.excepthook
    orig_texcepthook = threading.excepthook
    orig_launch_dir = os.environ.get("APP_LAUNCH_DIR")
    orig_u2 = os.environ.get("UIAUTOMATOR2_DATA")
    try:
        mod = importlib.import_module("runtime.run_bot")
        yield mod
    finally:
        os.chdir(orig_cwd)
        sys.excepthook = orig_excepthook
        threading.excepthook = orig_texcepthook
        if orig_launch_dir is None:
            os.environ.pop("APP_LAUNCH_DIR", None)
        else:
            os.environ["APP_LAUNCH_DIR"] = orig_launch_dir
        if orig_u2 is None:
            os.environ.pop("UIAUTOMATOR2_DATA", None)
        else:
            os.environ["UIAUTOMATOR2_DATA"] = orig_u2


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", " Yes "])
def test_supported_false_when_updater_disabled(monkeypatch, value):
    monkeypatch.delenv("CRB_INSTANCE_DIR", raising=False)
    monkeypatch.setenv("CRB_DISABLE_UPDATER", value)
    assert client.updater_disabled() is True
    assert client.supported() is False


@pytest.mark.parametrize("value", [None, "", "0", "false", "no"])
def test_supported_true_when_updater_enabled(monkeypatch, value):
    monkeypatch.delenv("CRB_INSTANCE_DIR", raising=False)
    if value is None:
        monkeypatch.delenv("CRB_DISABLE_UPDATER", raising=False)
    else:
        monkeypatch.setenv("CRB_DISABLE_UPDATER", value)
    assert client.updater_disabled() is False
    assert client.supported() is True


def test_supported_still_respects_instance_dir(monkeypatch):
    monkeypatch.setenv("CRB_DISABLE_UPDATER", "0")
    monkeypatch.setenv("CRB_INSTANCE_DIR", "/tmp/fake-farm-instance")
    assert client.supported() is False


def test_apply_emulator_env_sets_host_and_port(monkeypatch, run_bot_module):
    calls: dict[str, list[str]] = {"host": [], "port": []}
    fake_adb = types.SimpleNamespace(
        set_host=lambda h: calls["host"].append(h),
        set_port=lambda p: calls["port"].append(p),
    )
    monkeypatch.setitem(sys.modules, "adb", fake_adb)
    monkeypatch.setenv("CRB_EMULATOR_HOST", "redroid")
    monkeypatch.setenv("CRB_EMULATOR_PORT", "5555")

    run_bot_module.apply_emulator_env()

    assert calls["host"] == ["redroid"]
    assert calls["port"] == ["5555"]


def test_apply_emulator_env_skips_when_unset(monkeypatch, run_bot_module):
    calls: dict[str, list[str]] = {"host": [], "port": []}
    fake_adb = types.SimpleNamespace(
        set_host=lambda h: calls["host"].append(h),
        set_port=lambda p: calls["port"].append(p),
    )
    monkeypatch.setitem(sys.modules, "adb", fake_adb)
    monkeypatch.delenv("CRB_EMULATOR_HOST", raising=False)
    monkeypatch.delenv("CRB_EMULATOR_PORT", raising=False)

    run_bot_module.apply_emulator_env()

    assert calls["host"] == []
    assert calls["port"] == []


def test_apply_emulator_env_handles_errors_gracefully(monkeypatch, run_bot_module):
    def _boom(_value):
        raise RuntimeError("boom")

    fake_adb = types.SimpleNamespace(set_host=_boom, set_port=_boom)
    monkeypatch.setitem(sys.modules, "adb", fake_adb)
    monkeypatch.setenv("CRB_EMULATOR_HOST", "redroid")

    run_bot_module.apply_emulator_env()


def test_finish_update_first_skips_when_disabled(monkeypatch, run_bot_module):
    monkeypatch.delenv("CRB_INSTANCE_DIR", raising=False)
    monkeypatch.setenv("CRB_DISABLE_UPDATER", "1")
    called = False

    def _fail_import(*_args, **_kwargs):
        nonlocal called
        called = True
        raise AssertionError("update engine should not be loaded when CRB_DISABLE_UPDATER=1")

    monkeypatch.setattr(importlib.util, "spec_from_file_location", _fail_import)
    run_bot_module._finish_update_first()
    assert called is False
