"""Transport protocol for emulator screen capture and input injection."""
from __future__ import annotations

from typing import Protocol, runtime_checkable

import numpy as np


@runtime_checkable
class Transport(Protocol):
    """Protocol implemented by emulator capture and input backends."""

    name: str

    def capture(self) -> np.ndarray | None:
        """Capture the current screen as a BGR uint8 ndarray, or None on failure."""
        ...

    def tap(self, x: int, y: int) -> bool:
        """Tap at screen coordinates (x, y). Returns True on dispatch."""
        ...

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int) -> bool:
        """Swipe from (x1, y1) to (x2, y2) over duration_ms. Returns True on dispatch."""
        ...

    def close(self) -> None:
        """Release any resources held by this transport."""
        ...
