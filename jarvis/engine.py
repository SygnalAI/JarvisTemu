"""Движок жестов: поток (время, 21 точка руки) → команды + состояние для отрисовки.

Не знает ничего про камеру, MediaPipe и Windows — только про точки и время.
"""

from __future__ import annotations

from dataclasses import dataclass

from .commands import Command, MouseDown, MouseUp, MoveCursor, Scroll
from .config import Config
from .geometry import OneEuroFilter, Point, ZoneMapper
from .poses import Landmarks, Pose, classify


@dataclass(frozen=True)
class MenuState:
    center: tuple[int, int]
    items: list[tuple[int, int]]
    labels: list[str]
    hover: int | None
    opened_at: float


@dataclass(frozen=True)
class EngineState:
    pose: Pose | None
    cursor: tuple[int, int] | None
    pinching: bool
    menu_progress: float | None
    menu: MenuState | None
    paused: bool


def _mid(a, b) -> Point:
    return (a[0] + b[0]) / 2, (a[1] + b[1]) / 2


class Engine:
    def __init__(self, cfg: Config, screen: tuple[int, int]):
        self.cfg = cfg
        self.screen = screen
        self.mapper = ZoneMapper(cfg.zone, screen)
        self._point_filter = OneEuroFilter(cfg.cursor.min_cutoff, cfg.cursor.beta)
        self._pinch_filter = OneEuroFilter(cfg.cursor.min_cutoff, cfg.cursor.beta)
        self._paused = False
        self._reset_tracking()
        self._cursor_f: Point | None = None  # курсор с дробной частью
        self._cursor: tuple[int, int] | None = None  # последний отправленный

    # ---------- публичное ----------

    @property
    def state(self) -> EngineState:
        return EngineState(
            pose=self._stable,
            cursor=self._cursor,
            pinching=self._mouse_down,
            menu_progress=None,
            menu=None,
            paused=self._paused,
        )

    def set_paused(self, paused: bool) -> list[Command]:
        cmds: list[Command] = []
        if paused and not self._paused:
            cmds = self._release()
            self._reset_tracking()
        self._paused = paused
        return cmds

    def update(self, t: float, lm: Landmarks | None) -> list[Command]:
        if self._paused:
            return []
        if lm is None:
            cmds = self._release()
            self._reset_tracking()
            return cmds

        raw = classify(lm, self.cfg.poses, was_pinching=self._raw == Pose.PINCH)
        self._raw = raw
        self._raw_count = self._raw_count + 1 if raw == self._raw_candidate else 1
        self._raw_candidate = raw
        prev = self._stable
        if self._raw_count >= self.cfg.poses.pose_frames:
            self._stable = raw

        cmds: list[Command] = []
        if prev != self._stable:
            cmds += self._on_leave(prev, t)
            self._on_enter(self._stable, t, lm, cmds)
        cmds += self._on_hold(self._stable, t, lm)
        return cmds

    # ---------- переходы поз ----------

    def _reset_tracking(self) -> None:
        self._raw: Pose | None = None
        self._raw_candidate: Pose | None = None
        self._raw_count = 0
        self._stable: Pose | None = None
        self._mouse_down = False
        self._freeze_until = 0.0
        self._pinch_anchor: Point | None = None
        self._pinch_origin: Point | None = None
        self._scroll_anchor: float | None = None
        self._point_filter.reset()
        self._pinch_filter.reset()

    def _release(self) -> list[Command]:
        if self._mouse_down:
            self._mouse_down = False
            return [MouseUp()]
        return []

    def _on_leave(self, pose: Pose | None, t: float) -> list[Command]:
        cmds: list[Command] = []
        if pose == Pose.PINCH:
            cmds += self._release()
            self._freeze_until = t + self.cfg.cursor.click_freeze_s
            self._point_filter.reset()
        if pose == Pose.TWO:
            self._scroll_anchor = None
        return cmds

    def _on_enter(self, pose: Pose | None, t: float, lm: Landmarks, cmds: list[Command]) -> None:
        if pose == Pose.PINCH:
            self._mouse_down = True
            cmds.append(MouseDown())
            self._freeze_until = t + self.cfg.cursor.click_freeze_s
            self._pinch_anchor = None
            self._pinch_filter.reset()
        elif pose == Pose.TWO:
            self._scroll_anchor = self._scroll_y(lm)

    def _on_hold(self, pose: Pose | None, t: float, lm: Landmarks) -> list[Command]:
        if pose == Pose.POINT:
            if t < self._freeze_until:
                return []
            p = self._point_filter(t, (lm[8][0], lm[8][1]))
            return self._move_to(self._to_screen_f(p))
        if pose == Pose.PINCH:
            return self._drag(t, lm)
        if pose == Pose.TWO:
            return self._scroll(lm)
        return []

    # ---------- курсор ----------

    def _to_screen_f(self, p: Point) -> Point:
        sx, sy = self.mapper.scale()
        z = self.cfg.zone
        x = min(max((p[0] - z.x0) * sx, 0.0), self.screen[0] - 1.0)
        y = min(max((p[1] - z.y0) * sy, 0.0), self.screen[1] - 1.0)
        return x, y

    def _move_to(self, p: Point) -> list[Command]:
        """Двигает курсор, если он сместился хотя бы на пиксель от последней точки."""
        x = min(max(p[0], 0.0), self.screen[0] - 1.0)
        y = min(max(p[1], 0.0), self.screen[1] - 1.0)
        if self._cursor_f is not None and max(abs(x - self._cursor_f[0]), abs(y - self._cursor_f[1])) < 1.0:
            return []
        self._cursor_f = (x, y)
        pos = (round(x), round(y))
        if pos == self._cursor:
            return []
        self._cursor = pos
        return [MoveCursor(*pos)]

    def _drag(self, t: float, lm: Landmarks) -> list[Command]:
        """Во время щипка курсор едет относительно точки, где щипок «устоялся»."""
        p = self._pinch_filter(t, _mid(lm[4], lm[8]))
        if t < self._freeze_until:
            return []
        if self._pinch_anchor is None:
            self._pinch_anchor = p
            self._pinch_origin = self._cursor_f or self._to_screen_f(p)
            return []
        sx, sy = self.mapper.scale()
        ox, oy = self._pinch_origin
        return self._move_to((ox + (p[0] - self._pinch_anchor[0]) * sx, oy + (p[1] - self._pinch_anchor[1]) * sy))

    # ---------- прокрутка ----------

    @staticmethod
    def _scroll_y(lm: Landmarks) -> float:
        return (lm[8][1] + lm[12][1]) / 2

    def _scroll(self, lm: Landmarks) -> list[Command]:
        y = self._scroll_y(lm)
        if self._scroll_anchor is None:
            self._scroll_anchor = y
            return []
        step = self.cfg.gestures.scroll_step
        # round(..., 6) гасит погрешность float: -0.12/0.04 = -2.9999999999999996
        n = int(round((self._scroll_anchor - y) / step, 6))
        if n == 0:
            return []
        self._scroll_anchor -= n * step
        return [Scroll(n)]
