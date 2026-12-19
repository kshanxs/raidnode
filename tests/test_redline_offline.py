"""Offline tests for red-line detection and screenshot replay."""
from __future__ import annotations

import cv2
import pytest

from attack import redline
from tools.replay_screenshots import replay


def test_replay_rejects_missing_dir(tmp_path):
    missing = tmp_path / "does-not-exist"
    with pytest.raises(FileNotFoundError):
        replay(missing)


def test_replay_handles_uniform_frame_without_crashing(tmp_path, synthetic_frame):
    frame = synthetic_frame(1600, 900, (80, 140, 60))
    assert cv2.imwrite(str(tmp_path / "green.png"), frame)

    report = replay(tmp_path, ["redline", "damage", "stars"])
    assert report["frames"] == 1
    assert report["errors"] == 0
    assert report["results"][0]["shape"] == [900, 1600, 3]


def test_redline_detect_on_uniform_frame_returns_dict_or_none(synthetic_frame):
    frame = synthetic_frame(1600, 900, (80, 140, 60))
    result = redline.detect(frame)
    assert result is None or (isinstance(result, dict) and set(result.keys()).issubset({0, 1, 2, 3}))
