"""Emulator capture and input transport package."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .adb_transport import AdbTransport
from .base import Transport
from .scrcpy_transport import ScrcpyTransport

__all__ = [
    "Transport",
    "AdbTransport",
    "ScrcpyTransport",
    "get_transport",
]


def get_transport(
    cfg: Mapping[str, Any] | None,
    adb_transport: Transport | None = None,
    serial: str = "",
    adb_path: str = "adb",
) -> Transport:
    """Select the configured Transport backend, defaulting to AdbTransport."""
    if adb_transport is None:
        import adb

        adb_transport = adb.get_adb_transport()
        if not serial:
            serial = adb.get_active_target()
        if adb_path == "adb":
            adb_path = adb._resolve_adb_path() or "adb"

    mode = "adb"
    if isinstance(cfg, Mapping):
        raw_mode = cfg.get("EMULATOR_TRANSPORT", "adb")
        if isinstance(raw_mode, str) and raw_mode.strip():
            mode = raw_mode.strip().lower()

    if mode == "scrcpy":
        max_size = 1600
        max_fps = 15
        bit_rate = 2_000_000
        stale_after_s = 3.0
        scrcpy_bin: str | None = None
        if isinstance(cfg, Mapping):
            max_size = int(cfg.get("SCRCPY_MAX_SIZE") or max_size)
            max_fps = int(cfg.get("SCRCPY_MAX_FPS") or max_fps)
            bit_rate = int(cfg.get("SCRCPY_BIT_RATE") or bit_rate)
            stale_after_s = float(cfg.get("SCRCPY_STALE_AFTER_S") or stale_after_s)
            raw_bin = cfg.get("SCRCPY_BIN")
            scrcpy_bin = str(raw_bin).strip() if isinstance(raw_bin, str) and raw_bin.strip() else None
        return ScrcpyTransport(
            serial=serial,
            adb_path=adb_path,
            fallback=adb_transport,
            max_size=max_size,
            max_fps=max_fps,
            bit_rate=bit_rate,
            stale_after_s=stale_after_s,
            scrcpy_bin=scrcpy_bin,
        )

    return adb_transport
