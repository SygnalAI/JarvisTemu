import json
from pathlib import Path

import pytest

from jarvis.config import PoseConfig
from jarvis.poses import Pose, classify, fingers_extended, hand_scale, palm_center, pinch_ratio

HANDS = json.loads((Path(__file__).parent / "fixtures" / "hands.json").read_text())
CFG = PoseConfig()

CASES = [
    ("fist", 0, Pose.FIST),
    ("pointing_up", 0, Pose.POINT),
    ("pointing_up_rotated", 0, Pose.POINT),
    ("victory", 0, Pose.TWO),
    ("thumb_up", 0, Pose.OTHER),
    ("right_hands", 0, Pose.PALM),
    ("right_hands", 1, Pose.PALM),
    ("left_hands", 0, Pose.PALM),
    ("left_hands", 1, Pose.PALM),
]


@pytest.mark.parametrize("name,idx,expected", CASES)
def test_real_photo_pose(name, idx, expected):
    assert classify(HANDS[name][idx], CFG) == expected


@pytest.mark.parametrize("name,idx,expected", CASES)
def test_mirror_invariant(name, idx, expected):
    mirrored = [[1 - x, y, z] for x, y, z in HANDS[name][idx]]
    assert classify(mirrored, CFG) == expected


def _with_thumb_at(lm, ratio):
    """Ставит кончик большого пальца на расстояние ratio*hand_scale от кончика указательного."""
    lm = [list(p) for p in lm]
    s = hand_scale(lm)
    tip = lm[8]
    lm[4] = [tip[0] + ratio * s, tip[1], tip[2]]
    return lm


def test_synthetic_pinch():
    lm = [list(p) for p in HANDS["pointing_up"][0]]
    lm[4] = [lm[8][0] + 0.01, lm[8][1] + 0.01, lm[8][2]]
    assert classify(lm, CFG) == Pose.PINCH


def test_pinch_hysteresis():
    lm = _with_thumb_at(HANDS["pointing_up"][0], 0.42)
    assert abs(pinch_ratio(lm) - 0.42) < 1e-6
    assert classify(lm, CFG, was_pinching=False) != Pose.PINCH
    assert classify(lm, CFG, was_pinching=True) == Pose.PINCH


def test_fist_is_not_pinch():
    assert classify(HANDS["fist"][0], CFG, was_pinching=True) == Pose.FIST


def test_fingers_extended_shapes():
    assert fingers_extended(HANDS["victory"][0], CFG)[1:] == (True, True, False, False)
    assert fingers_extended(HANDS["fist"][0], CFG) == (False,) * 5


def test_palm_center_is_mean_of_palm_points():
    lm = HANDS["right_hands"][0]
    cx, cy = palm_center(lm)
    ids = (0, 5, 9, 13, 17)
    assert abs(cx - sum(lm[i][0] for i in ids) / 5) < 1e-9
    assert abs(cy - sum(lm[i][1] for i in ids) / 5) < 1e-9


def test_curled_index_pinch():
    """В живом щипке указательный согнут: кончик ближе к запястью, чем средний сустав."""
    lm = [list(p) for p in HANDS["pointing_up"][0]]
    w, pip = lm[0], lm[6]
    lm[8] = [w[0] + (pip[0] - w[0]) * 0.9, w[1] + (pip[1] - w[1]) * 0.9, pip[2]]
    lm[4] = [lm[8][0] + 0.005, lm[8][1], lm[8][2]]
    assert classify(lm, CFG) == Pose.PINCH
