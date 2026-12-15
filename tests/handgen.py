"""Синтетические руки для тестов движка: настоящие точки с фото, перенесённые и масштабированные."""

from __future__ import annotations

import json
from pathlib import Path

from jarvis.poses import hand_scale, palm_center

_HANDS = json.loads((Path(__file__).parent / "fixtures" / "hands.json").read_text())

# поза -> (исходная рука, якорь: "tip" = кончик указательного, "palm" = центр ладони)
_BASE = {
    "point": (_HANDS["pointing_up"][0], "tip"),
    "pinch": (_HANDS["pointing_up"][0], "tip"),
    "two": (_HANDS["victory"][0], "tip"),
    # ладонь пальцами вверх (на фото right_hands одна рука смотрит вниз)
    "palm": (next(h for h in _HANDS["right_hands"] if h[8][1] < h[0][1]), "palm"),
    "fist": (_HANDS["fist"][0], "palm"),
    "relaxed": (_HANDS["thumb_up"][0], "palm"),
}


def hand(pose: str, at=(0.5, 0.45), size: float = 0.15) -> list[list[float]]:
    src, anchor = _BASE[pose]
    ax, ay = (src[8][0], src[8][1]) if anchor == "tip" else palm_center(src)
    k = size / hand_scale(src)
    lm = [[(x - ax) * k + at[0], (y - ay) * k + at[1], z * k] for x, y, z in src]
    if pose == "pinch":
        lm[4] = [lm[8][0] + 0.1 * size, lm[8][1] + 0.05 * size, lm[8][2]]
    return lm


def stream(pose, t0, duration, fps=30.0, at=(0.5, 0.45), to=None, size=0.15):
    """Кадры (t, точки) позы pose длительностью duration; рука едет из at в to."""
    to = to or at
    n = max(1, round(duration * fps))
    out = []
    for i in range(n):
        f = i / (n - 1) if n > 1 else 1.0
        p = (at[0] + (to[0] - at[0]) * f, at[1] + (to[1] - at[1]) * f)
        out.append((t0 + i / fps, hand(pose, p, size)))
    return out


def gone(t0, duration, fps=30.0):
    n = max(1, round(duration * fps))
    return [(t0 + i / fps, None) for i in range(n)]


def end(frames):
    """Время сразу после последнего кадра."""
    return frames[-1][0] + 1 / 30


def feed(engine, frames):
    cmds = []
    for t, lm in frames:
        cmds.extend(engine.update(t, lm))
    return cmds
