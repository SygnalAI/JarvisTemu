"""Поза руки по 21 точке MediaPipe. Чистые функции, без камеры и ОС.

Нумерация точек: 0 — запястье; 1–4 большой; 5–8 указательный; 9–12 средний;
13–16 безымянный; 17–20 мизинец (у каждого пальца: основание … кончик).
"""

from __future__ import annotations

from enum import Enum
from typing import Sequence

from .config import PoseConfig
from .geometry import Point, dist

Landmarks = Sequence[Sequence[float]]

# (кончик, средний сустав) для указательного, среднего, безымянного и мизинца
_FINGERS = ((8, 6), (12, 10), (16, 14), (20, 18))


class Pose(str, Enum):
    POINT = "POINT"  # поднят только указательный
    PINCH = "PINCH"  # большой и указательный сведены
    TWO = "TWO"  # указательный + средний
    PALM = "PALM"  # раскрытая ладонь
    FIST = "FIST"  # кулак
    OTHER = "OTHER"


def hand_scale(lm: Landmarks) -> float:
    """Размер ладони: от запястья до основания среднего пальца."""
    return dist(lm[0], lm[9]) or 1e-6


def pinch_ratio(lm: Landmarks) -> float:
    return dist(lm[4], lm[8]) / hand_scale(lm)


def _thumb_ratio(lm: Landmarks) -> float:
    return dist(lm[4], lm[5]) / hand_scale(lm)


def _finger_ratio(lm: Landmarks, tip: int, pip: int) -> float:
    return dist(lm[0], lm[tip]) / (dist(lm[0], lm[pip]) or 1e-6)


def fingers_extended(lm: Landmarks, cfg: PoseConfig) -> tuple[bool, bool, bool, bool, bool]:
    """(большой, указательный, средний, безымянный, мизинец) — выпрямлен ли палец."""
    thumb = _thumb_ratio(lm) > cfg.thumb_ratio
    rest = tuple(_finger_ratio(lm, t, p) > cfg.extend_ratio for t, p in _FINGERS)
    return (thumb, *rest)  # type: ignore[return-value]


def palm_center(lm: Landmarks) -> Point:
    ids = (0, 5, 9, 13, 17)
    return sum(lm[i][0] for i in ids) / 5, sum(lm[i][1] for i in ids) / 5


def classify(lm: Landmarks, cfg: PoseConfig, was_pinching: bool = False) -> Pose:
    thumb, index, middle, ring, pinky = fingers_extended(lm, cfg)
    limit = cfg.pinch_off if was_pinching else cfg.pinch_on
    # В кулаке кончик указательного прижат к ладони (~0.7), в щипке — нет.
    index_not_folded = dist(lm[0], lm[8]) > cfg.pinch_index_min * dist(lm[0], lm[6])
    if pinch_ratio(lm) < limit and index_not_folded:
        return Pose.PINCH
    if index and middle and ring and pinky:
        return Pose.PALM
    if not (index or middle or ring or pinky):
        return Pose.OTHER if thumb else Pose.FIST
    if index and middle and not ring and not pinky:
        return Pose.TWO
    if index and not middle and not ring and not pinky:
        return Pose.POINT
    return Pose.OTHER
