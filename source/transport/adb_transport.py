"""ADB transport adapter wrapping existing adb.py capture and input callables."""
from __future__ import annotations

from typing import Callable

import numpy as np


class AdbTransport:
    """Default Transport backed by adb.py capture and input functions."""

    name: str = "adb"

    def __init__(
        self,
        capture_fn: Callable[[], np.ndarray | None],
        tap_fn: Callable[[int, int], object],
        swipe_fn: Callable[[int, int, int, int, int], object],
    ) -> None:
        self._capture_fn = capture_fn
        self._tap_fn = tap_fn
        self._swipe_fn = swipe_fn

    def capture(self) -> np.ndarray | None:
        return self._capture_fn()

    def tap(self, x: int, y: int) -> bool:
        res = self._tap_fn(int(x), int(y))
        return True if res is None else bool(res)

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int) -> bool:
        res = self._swipe_fn(int(x1), int(y1), int(x2), int(y2), int(duration_ms))
        return True if res is None else bool(res)

    def close(self) -> None:
        return None
