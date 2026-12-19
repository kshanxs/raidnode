"""Unit tests for normalized coordinate helpers and red-line sanity validation."""
from __future__ import annotations

import pytest

import coords
import fixed_points as fp
from attack import redline
from smart import basereader


def test_scale_point_identity_at_1600x900():
    assert coords.scale_point((104, 791), (1600, 900)) == (104, 791)
    assert fp.scale_point(fp.HOME_ATTACK_BUTTON, fp.coords.REF_SIZE if hasattr(fp, "coords") else (1600, 900)) == (104, 791)


def test_scale_point_to_1920x1080():
    assert coords.scale_point((800, 450), (1920, 1080)) == (960, 540)


def test_scale_box_to_1280x720():
    assert coords.scale_box((0, 0, 1600, 900), (1280, 720)) == (0, 0, 1280, 720)
    assert fp.scale_box((100, 200, 500, 600), (1280, 720)) == (80, 160, 400, 480)


@pytest.mark.parametrize(
    ("target_size", "ref_size"),
    [
        ((0, 900), (1600, 900)),
        ((1600, 0), (1600, 900)),
        ((-1600, 900), (1600, 900)),
        ((1600, -900), (1600, 900)),
        ((1600, 900), (0, 900)),
        ((1600, 900), (1600, -1)),
    ],
)
def test_scale_point_rejects_non_positive_size(target_size, ref_size):
    with pytest.raises(ValueError):
        coords.scale_point((100, 100), target_size, ref_size=ref_size)
    with pytest.raises(ValueError):
        coords.scale_box((0, 0, 100, 100), target_size, ref_size=ref_size)


def test_norm_and_denorm_roundtrip():
    pt = (104, 791)
    npt = coords.norm_point(pt)
    assert npt == pytest.approx((104 / 1600, 791 / 900))
    assert coords.denorm_point(npt, (1600, 900)) == pt
    assert coords.denorm_point(coords.norm_point((800, 450)), (1920, 1080)) == (960, 540)


def test_validate_depths_rejects_implausibly_close_line():
    # Edge 2 perpendicular from (800, 450) has ~414 px inward distance; depth 390 puts line ~24 px from TH.
    depths = {
        0: [20.0] * 10,
        1: [20.0] * 10,
        2: [390.0] * 10,
        3: [20.0] * 10,
    }
    assert redline.validate_depths(depths, (800, 450)) is False


def test_validate_depths_accepts_plausible_line():
    depths = {i: [20.0] * 10 for i in range(4)}
    assert redline.validate_depths(depths, (800, 450)) is True


def test_validate_depths_rejects_none_or_empty():
    assert redline.validate_depths(None, (800, 450)) is False
    assert redline.validate_depths({}, (800, 450)) is False
    assert redline.validate_depths({0: []}, (800, 450)) is False
    assert redline.validate_depths({99: [20.0]}, (800, 450)) is False
    assert redline.validate_depths({0: [20.0]}, None) is False


def test_save_bad_redline_rate_limited_and_safe_noop(tmp_path, monkeypatch, synthetic_frame):
    assert redline.save_bad_redline(None) is None

    monkeypatch.setattr(redline, "_bad_redline_dir", lambda: tmp_path / "redline_bad")
    monkeypatch.setattr(redline, "_LAST_BAD_SAVE_TS", None)

    frame = synthetic_frame(160, 90)
    saved = redline.save_bad_redline(frame, tag="test_bad", min_interval_s=600.0)
    assert saved is not None
    assert (tmp_path / "redline_bad").exists()

    # Second call inside min_interval_s is rate-limited.
    assert redline.save_bad_redline(frame, tag="test_bad", min_interval_s=600.0) is None


def test_basereader_entry_point_rejects_bad_depths_and_saves_diagnostic(monkeypatch, synthetic_frame):
    frame = synthetic_frame()
    saved_calls = []

    class _FakeVision:
        def grab(self):
            return frame

    monkeypatch.setattr(redline, "detect", lambda _f: {1: [20.0] * 10, 2: [390.0] * 10, 3: [20.0] * 10})
    monkeypatch.setattr(redline, "save_bad_redline", lambda f, tag="bad", min_interval_s=600.0: saved_calls.append((f, tag)))

    assert basereader.entry_point({}, _FakeVision(), (800, 450)) is None
    assert len(saved_calls) == 1
    assert saved_calls[0][1] == "basereader"
