"""Offline unit tests for emulator transport selection and scrcpy fallback behavior."""
from __future__ import annotations

import logging

import numpy as np

import adb
from transport import AdbTransport, ScrcpyTransport, Transport, get_transport


def _make_stub_adb(synthetic_frame):
    calls: dict[str, list | int] = {"captures": 0, "taps": [], "swipes": []}
    fallback_frame = synthetic_frame(1600, 900, (10, 20, 30))

    def _cap():
        calls["captures"] += 1
        return fallback_frame.copy()

    def _tap(x: int, y: int):
        calls["taps"].append((x, y))
        return True

    def _swipe(x1: int, y1: int, x2: int, y2: int, duration: int = 300):
        calls["swipes"].append((x1, y1, x2, y2, duration))
        return True

    return AdbTransport(_cap, _tap, _swipe), calls, fallback_frame


def test_factory_defaults_to_adb_transport(synthetic_frame):
    stub_adb, _, _ = _make_stub_adb(synthetic_frame)

    t_none = get_transport(None, adb_transport=stub_adb)
    t_empty = get_transport({}, adb_transport=stub_adb)
    t_adb = get_transport({"EMULATOR_TRANSPORT": "adb"}, adb_transport=stub_adb)
    t_default_factory = get_transport({})

    assert t_none is stub_adb
    assert t_empty is stub_adb
    assert t_adb is stub_adb
    assert isinstance(t_default_factory, AdbTransport)
    assert isinstance(t_default_factory, Transport)
    assert t_default_factory.name == "adb"

    t_scrcpy = get_transport({"EMULATOR_TRANSPORT": "scrcpy"}, adb_transport=stub_adb, serial="127.0.0.1:5556")
    assert isinstance(t_scrcpy, ScrcpyTransport)
    assert t_scrcpy.name == "scrcpy"
    t_scrcpy.close()


def test_scrcpy_falls_back_to_adb_when_binary_missing(caplog, monkeypatch, synthetic_frame):
    stub_adb, calls, fallback_frame = _make_stub_adb(synthetic_frame)
    monkeypatch.setattr("transport.scrcpy_transport.shutil.which", lambda _name: None)

    transport = ScrcpyTransport(
        serial="127.0.0.1:5556",
        adb_path="adb",
        fallback=stub_adb,
        scrcpy_bin=None,
    )

    with caplog.at_level(logging.WARNING, logger="transport.scrcpy_transport"):
        img1 = transport.capture()
        img2 = transport.capture()
        assert transport.tap(120, 240) is True
        assert transport.swipe(10, 20, 300, 400, 250) is True

    assert np.array_equal(img1, fallback_frame)
    assert np.array_equal(img2, fallback_frame)
    assert calls["captures"] == 2
    assert calls["taps"] == [(120, 240)]
    assert calls["swipes"] == [(10, 20, 300, 400, 250)]

    warnings = [rec for rec in caplog.records if rec.levelno >= logging.WARNING]
    assert len(warnings) == 1
    assert "scrcpy" in warnings[0].message.lower()


def test_scrcpy_stale_frame_triggers_reconnect_and_fallback(synthetic_frame):
    stub_adb, calls, fallback_frame = _make_stub_adb(synthetic_frame)
    scrcpy_frame = synthetic_frame(1600, 900, (99, 150, 42))
    now = [100.0]
    start_attempts = [0]
    teardown_calls = [0]

    transport_ref: list[ScrcpyTransport] = []

    def _start_stream() -> bool:
        start_attempts[0] += 1
        transport_ref[0].push_frame(scrcpy_frame, ts=now[0])
        return True

    transport = ScrcpyTransport(
        serial="127.0.0.1:5556",
        adb_path="adb",
        fallback=stub_adb,
        stale_after_s=2.0,
        scrcpy_bin="scrcpy",
        which_fn=lambda name: f"/usr/bin/{name}",
        clock_fn=lambda: now[0],
        stream_starter=_start_stream,
    )
    transport_ref.append(transport)

    orig_teardown = transport._teardown_stream

    def _tracked_teardown() -> None:
        teardown_calls[0] += 1
        orig_teardown()

    transport._teardown_stream = _tracked_teardown  # type: ignore[method-assign]

    # Fresh frame comes directly from scrcpy buffer without hitting ADB fallback.
    frame1 = transport.capture()
    assert np.array_equal(frame1, scrcpy_frame)
    assert calls["captures"] == 0
    assert start_attempts[0] == 1

    # Advance past stale_after_s -> tears down stream and falls back to ADB.
    now[0] = 103.5
    frame2 = transport.capture()
    assert np.array_equal(frame2, fallback_frame)
    assert calls["captures"] == 1
    assert teardown_calls[0] == 1
    assert transport._last_frame is None

    # Next capture attempts reconnect (_start_stream called again).
    frame3 = transport.capture()
    assert np.array_equal(frame3, scrcpy_frame)
    assert start_attempts[0] == 2
    assert calls["captures"] == 1

    transport.close()
    assert transport._last_frame is None
    assert transport._last_frame_ts == 0.0


def test_scrcpy_frame_shape_normalized_or_rejected(synthetic_frame):
    stub_adb, calls, fallback_frame = _make_stub_adb(synthetic_frame)
    now = [50.0]

    transport = ScrcpyTransport(
        serial="127.0.0.1:5556",
        adb_path="adb",
        fallback=stub_adb,
        stale_after_s=5.0,
        which_fn=lambda _name: None,
        clock_fn=lambda: now[0],
    )

    # 4-channel BGRA frame is normalized to 3-channel BGR.
    bgra = np.zeros((900, 1600, 4), dtype=np.uint8)
    bgra[:, :, :3] = (11, 22, 33)
    bgra[:, :, 3] = 255
    transport.push_frame(bgra, ts=now[0])
    normalized = transport.capture()
    assert normalized is not None
    assert normalized.shape == (900, 1600, 3)
    assert normalized.dtype == np.uint8
    assert tuple(normalized[0, 0]) == (11, 22, 33)
    assert calls["captures"] == 0

    # Corrupt, empty, 1D, 2D, and wrong-channel frames fall back cleanly without raising.
    bad_frames = [
        b"not-an-image",
        np.empty((0, 0, 3), dtype=np.uint8),
        np.zeros((100,), dtype=np.uint8),
        np.zeros((900, 1600), dtype=np.uint8),
        np.zeros((900, 1600, 1), dtype=np.uint8),
    ]
    for idx, bad in enumerate(bad_frames, start=1):
        transport.push_frame(bad, ts=now[0])
        out = transport.capture()
        assert np.array_equal(out, fallback_frame)
        assert calls["captures"] == idx
        assert transport._last_frame is None

    transport.close()


def test_adb_configure_transport_and_monkeypatch_compat(monkeypatch, fake_adb, synthetic_frame):
    # Existing conftest fake_adb monkeypatch continues to intercept adb.screenshot/tap/swipe.
    img = adb.screenshot()
    assert img.shape == (900, 1600, 3)
    adb.tap(100, 200)
    adb.swipe(10, 20, 30, 40, 250)
    assert fake_adb["screenshots"] == 1
    assert len(fake_adb["taps"]) == 1
    assert fake_adb["swipes"] == [(10, 20, 30, 40, 250)]

    # Configuring transport via adb.configure_transport switches active transport cleanly.
    try:
        active = adb.configure_transport({"EMULATOR_TRANSPORT": "scrcpy", "SCRCPY_BIN": "/nonexistent/scrcpy"})
        assert isinstance(active, ScrcpyTransport)
        assert adb.EMULATOR_TRANSPORT == "scrcpy"
    finally:
        restored = adb.configure_transport({"EMULATOR_TRANSPORT": "adb"})
        assert isinstance(restored, AdbTransport)
        assert adb.EMULATOR_TRANSPORT == "adb"
