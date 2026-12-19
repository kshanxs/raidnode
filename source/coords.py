"""Resolution-independent coordinate scaling and normalization helpers.

All fixed screen coordinates in ``fixed_points.py`` and ``attack/geometry.py``
assume the 1600x900 landscape reference resolution (``REF_SIZE``).
"""
from __future__ import annotations

REF_SIZE: tuple[int, int] = (1600, 900)


def _validate_size(size: tuple[int, int], name: str = "size") -> tuple[int, int]:
    w, h = size
    if w <= 0 or h <= 0:
        raise ValueError(f"{name} width and height must be > 0, got {size!r}")
    return int(w), int(h)


def scale_point(
    pt: tuple[int, int],
    target_size: tuple[int, int],
    ref_size: tuple[int, int] = REF_SIZE,
) -> tuple[int, int]:
    """Scale a 2D point from ``ref_size`` to ``target_size``, returning rounded ints."""
    rw, rh = _validate_size(ref_size, "ref_size")
    tw, th = _validate_size(target_size, "target_size")
    x, y = pt
    if (tw, th) == (rw, rh):
        return (int(round(x)), int(round(y)))
    return (int(round(x * tw / rw)), int(round(y * th / rh)))


def scale_box(
    box: tuple[int, int, int, int],
    target_size: tuple[int, int],
    ref_size: tuple[int, int] = REF_SIZE,
) -> tuple[int, int, int, int]:
    """Scale an ``(x1, y1, x2, y2)`` box from ``ref_size`` to ``target_size``."""
    x1, y1, x2, y2 = box
    sx1, sy1 = scale_point((x1, y1), target_size, ref_size)
    sx2, sy2 = scale_point((x2, y2), target_size, ref_size)
    return (sx1, sy1, sx2, sy2)


def norm_point(
    pt: tuple[int, int],
    ref_size: tuple[int, int] = REF_SIZE,
) -> tuple[float, float]:
    """Normalize a pixel point in ``ref_size`` to ``[0.0, 1.0]`` fractions."""
    rw, rh = _validate_size(ref_size, "ref_size")
    x, y = pt
    return (x / rw, y / rh)


def denorm_point(
    npt: tuple[float, float],
    target_size: tuple[int, int],
) -> tuple[int, int]:
    """Convert normalized coordinates back into rounded integer pixels for ``target_size``."""
    tw, th = _validate_size(target_size, "target_size")
    nx, ny = npt
    return (int(round(nx * tw)), int(round(ny * th)))
