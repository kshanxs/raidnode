"""Shared fixtures for offline tests (no live ADB or emulator required)."""
from __future__ import annotations

import numpy as np
import pytest


@pytest.fixture
def synthetic_frame():
    """Return a factory creating BGR uint8 frames (default 1600x900 solid green)."""

    def _make(w: int = 1600, h: int = 900, fill: tuple[int, int, int] = (80, 140, 60)) -> np.ndarray:
        frame = np.empty((h, w, 3), dtype=np.uint8)
        frame[:] = fill
        return frame

    return _make


@pytest.fixture
def fake_adb(monkeypatch, synthetic_frame):
    """Patch adb.screenshot/tap/swipe to record calls without touching a real device."""
    import adb

    calls: dict[str, list] = {"taps": [], "swipes": [], "screenshots": 0}
    default_img = synthetic_frame()

    def _screenshot(*_args, **_kwargs):
        calls["screenshots"] += 1
        return default_img.copy()

    def _tap(x, y, *_args, **_kwargs):
        calls["taps"].append((int(x), int(y)))
        return True

    def _swipe(x1, y1, x2, y2, duration=300, *_args, **_kwargs):
        calls["swipes"].append((int(x1), int(y1), int(x2), int(y2), int(duration)))
        return True

    monkeypatch.setattr(adb, "screenshot", _screenshot, raising=False)
    monkeypatch.setattr(adb, "tap", _tap, raising=False)
    monkeypatch.setattr(adb, "swipe", _swipe, raising=False)
    return calls
