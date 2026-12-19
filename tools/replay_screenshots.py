"""Offline screenshot replay tool for validating vision detectors without ADB.

Usage:
    python tools/replay_screenshots.py path/to/pngs --checks redline,damage,stars
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import cv2

REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = REPO_ROOT / "source"
if str(SOURCE_DIR) not in sys.path:
    sys.path.insert(0, str(SOURCE_DIR))


class _NullVision:
    """Minimal vision stub so battle_end helpers can run offline without templates."""

    templates: dict[str, Any] = {}

    def match_digit(self, _glyph) -> str:
        return ""


def replay(folder: Path, checks: list[str] | None = None) -> dict[str, Any]:
    """Run offline checks over all PNGs in `folder` and return a JSON-serializable report."""
    folder = Path(folder)
    if not folder.exists() or not folder.is_dir():
        raise FileNotFoundError(f"Screenshot folder not found: {folder}")

    active = [c.strip() for c in (checks or ["redline", "damage", "stars"]) if c.strip()]
    vision = _NullVision()
    images = sorted(folder.glob("*.png"))
    results: list[dict[str, Any]] = []
    errors = 0

    for img_path in images:
        frame = cv2.imread(str(img_path))
        entry: dict[str, Any] = {"file": img_path.name, "shape": None, "checks": {}, "error": None}
        if frame is None:
            entry["error"] = "failed to decode PNG"
            errors += 1
            results.append(entry)
            continue

        entry["shape"] = list(frame.shape)
        try:
            if "redline" in active:
                from attack import redline

                depths = redline.detect(frame)
                entry["checks"]["redline"] = {
                    "detected": depths is not None,
                    "edges": sorted(depths.keys()) if isinstance(depths, dict) else [],
                }
            if "damage" in active:
                import battle_end

                entry["checks"]["damage"] = battle_end.read_damage(vision, frame)
            if "stars" in active:
                import battle_end

                entry["checks"]["stars"] = battle_end.count_stars(vision, frame)
        except Exception as exc:
            entry["error"] = f"{type(exc).__name__}: {exc}"
            errors += 1
        results.append(entry)

    return {
        "folder": str(folder),
        "checks": active,
        "frames": len(images),
        "errors": errors,
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay saved 1600x900 PNGs through offline detectors.")
    parser.add_argument("folder", type=Path, help="Directory containing PNG screenshots")
    parser.add_argument(
        "--checks",
        default="redline,damage,stars",
        help="Comma-separated list of checks (redline,damage,stars)",
    )
    args = parser.parse_args(argv)
    report = replay(args.folder, [c for c in args.checks.split(",") if c.strip()])
    print(json.dumps(report, indent=2))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
