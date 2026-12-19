"""Multi-frame OCR/vision consensus helpers for spend/upgrade decision points."""
from __future__ import annotations

import math
import statistics
import time


def consensus_frames(cfg) -> int:
    """Return configured frame count for OCR consensus, clamped to 1..5 (default 1)."""
    raw = (cfg or {}).get('SMART_OCR_CONSENSUS_FRAMES', 1)
    if isinstance(raw, bool):
        return 1
    try:
        value = int(1 if raw is None or raw == '' else raw)
    except (TypeError, ValueError):
        value = 1
    return max(1, min(5, value))


def _is_scalar_number(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _consensus_scalar(readings: list, min_agree: int, max_rel_diff: float):
    if len(readings) < min_agree:
        return None

    if max_rel_diff > 0 and all(_is_scalar_number(v) for v in readings):
        best_cluster: list[int | float] = []
        for anchor in readings:
            cluster = [
                v
                for v in readings
                if abs(anchor - v) <= max(abs(anchor), abs(v)) * max_rel_diff
            ]
            if len(cluster) > len(best_cluster):
                best_cluster = cluster
        if len(best_cluster) < min_agree:
            return None
        med = statistics.median(best_cluster)
        if all(isinstance(v, int) and not isinstance(v, bool) for v in readings):
            return int(round(med))
        return float(med)

    buckets: list[list] = []
    for value in readings:
        if isinstance(value, float) and math.isnan(value):
            continue
        matched = False
        for bucket in buckets:
            sample = bucket[0]
            if isinstance(sample, bool) is isinstance(value, bool) and sample == value:
                bucket[1] += 1
                matched = True
                break
        if not matched:
            buckets.append([value, 1])

    if not buckets:
        return None
    best_value, best_count = max(buckets, key=lambda item: item[1])
    if best_count >= min_agree:
        return best_value
    return None


def read_with_consensus(
    grab_fn,
    reader_fn,
    frames: int = 3,
    min_agree: int = 2,
    max_rel_diff: float = 0.0,
    sleep_s: float = 0.15,
):
    """Read a value across up to `frames` grabs and return it only on consensus."""
    if frames <= 1 or min_agree <= 1:
        return reader_fn(grab_fn())

    readings = []
    for idx in range(frames):
        if idx > 0 and sleep_s > 0:
            time.sleep(sleep_s)
        value = reader_fn(grab_fn())
        if value is not None:
            readings.append(value)

    return _consensus_scalar(readings, min_agree=min_agree, max_rel_diff=max_rel_diff)


def _parse_resource_tuple(raw) -> tuple[int | float, int | float, int | float] | None:
    if not isinstance(raw, (tuple, list)) or len(raw) != 3:
        return None
    g, e, d = raw
    if not (_is_scalar_number(g) and _is_scalar_number(e) and _is_scalar_number(d)):
        return None
    return (g, e, d)


def read_resources_consensus(
    grab_fn,
    reader_fn,
    frames: int = 3,
    min_agree: int = 2,
    max_rel_diff: float = 0.0,
    sleep_s: float = 0.15,
) -> tuple[int, int, int] | None:
    """Read a `(gold, elixir, dark)` 3-tuple across frames with per-component consensus."""
    if frames <= 1 or min_agree <= 1:
        parsed = _parse_resource_tuple(reader_fn(grab_fn()))
        if parsed is None:
            return None
        return (int(round(parsed[0])), int(round(parsed[1])), int(round(parsed[2])))

    tuples: list[tuple[int | float, int | float, int | float]] = []
    for idx in range(frames):
        if idx > 0 and sleep_s > 0:
            time.sleep(sleep_s)
        parsed = _parse_resource_tuple(reader_fn(grab_fn()))
        if parsed is not None:
            tuples.append(parsed)

    if len(tuples) < min_agree:
        return None

    resolved: list[int] = []
    for idx in range(3):
        val = _consensus_scalar(
            [item[idx] for item in tuples],
            min_agree=min_agree,
            max_rel_diff=max_rel_diff,
        )
        if val is None:
            return None
        resolved.append(int(round(val)))

    return (resolved[0], resolved[1], resolved[2])
