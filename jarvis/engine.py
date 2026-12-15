"""Движок жестов: поток (время, 21 точка руки) → команды + состояние для отрисовки.

Не знает ничего про камеру, MediaPipe и Windows — только про точки и время.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace

from . import menu
from .commands import Command, Launch, MouseDown, MouseUp, MoveCursor, Scroll, WindowAction
from .config import Config
from .geometry import OneEuroFilter, Point, ZoneMapper, dist
from .poses import Landmarks, Pose, classify, palm_center

_STILL_WINDOW_S = 0.2  # за какой отрезок мерить скорость ладони
_GRAB_MOTION_WINDOW_S = 0.3  # ладонь перед «схватить» не должна была махать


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
    hand: tuple[int, int] | None = None  # кончик указательного на экране (кольцо прогресса)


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
        self._menu: MenuState | None = None
        self._lost_since: float | None = None
        self._actions_blocked_until = -1.0  # пауза после взмаха/закрытия
        self._reset_tracking()
        self._cursor_f: Point | None = None  # курсор с дробной частью
        self._cursor: tuple[int, int] | None = None  # последний отправленный

    # ---------- публичное ----------

    @property
    def state(self) -> EngineState:
        return EngineState(
            pose=self._stable,
            cursor=self._cursor,
            pinching=self._stable == Pose.PINCH,
            menu_progress=self._menu_progress,
            menu=self._menu,
            paused=self._paused,
            hand=self._hand,
        )

    def set_paused(self, paused: bool) -> list[Command]:
        cmds: list[Command] = []
        if paused and not self._paused:
            cmds = self._release()
            self._reset_tracking()
            self._menu = None
        self._paused = paused
        return cmds

    def update(self, t: float, lm: Landmarks | None) -> list[Command]:
        if self._paused:
            return []
        if lm is None:
            cmds = self._release()
            self._reset_tracking()
            if self._lost_since is None:
                self._lost_since = t
            if self._menu and t - self._lost_since > self.cfg.menu.lost_close_s:
                self._menu = None
            return cmds
        self._lost_since = None
        if self._menu and t - self._menu.opened_at > self.cfg.menu.timeout_s:
            self._menu = None

        raw = classify(lm, self.cfg.poses, was_pinching=self._raw == Pose.PINCH)
        self._raw = raw
        # точка руки на экране — кончик указательного: туда же встанет курсор, когда сложишь ☝
        self._hand = self.mapper.to_screen((lm[8][0], lm[8][1]))
        self._raw_count = self._raw_count + 1 if raw == self._raw_candidate else 1
        self._raw_candidate = raw
        prev = self._stable
        if self._raw_count >= self.cfg.poses.pose_frames:
            self._stable = raw

        cmds: list[Command] = []
        if raw == Pose.PALM:
            self._palm_hist.append((t, palm_center(lm)))
            cmds += self._check_swipe(t)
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
        self._pinch_for_menu = False
        self._palm_hist: deque[tuple[float, Point]] = deque()
        self._hold_start: float | None = None
        self._menu_progress: float | None = None
        self._last_palm_t: float | None = None
        self._last_palm_motion = 0.0
        self._last_swipe_t: float | None = None
        self._fist_since: float | None = None
        self._hand: tuple[int, int] | None = None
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
        if pose == Pose.PALM:
            self._remember_palm()
            self._palm_hist.clear()
            self._hold_start = None
            self._menu_progress = None
        if pose == Pose.FIST:
            self._fist_since = None
        return cmds

    def _on_enter(self, pose: Pose | None, t: float, lm: Landmarks, cmds: list[Command]) -> None:
        if pose == Pose.PINCH:
            self._freeze_until = t + self.cfg.cursor.click_freeze_s
            self._pinch_anchor = None
            self._pinch_filter.reset()
            if self._menu is not None:
                # щипок в меню — выбор пункта, а не клик мышью
                self._pinch_for_menu = True
                if self._menu.hover is not None:
                    cmds.append(Launch(self._menu.hover))
                self._menu = None
            else:
                self._pinch_for_menu = False
                self._mouse_down = True
                cmds.append(MouseDown())
        elif pose == Pose.TWO:
            self._scroll_anchor = self._scroll_y(lm)
        elif pose == Pose.FIST:
            recent_palm = self._last_palm_t is not None and t - self._last_palm_t <= self.cfg.gestures.grab_window_s
            swiped = (
                self._last_swipe_t is not None
                and self._last_palm_t is not None
                and self._last_palm_t - self._last_swipe_t <= _GRAB_MOTION_WINDOW_S
            )
            calm = self._last_palm_motion < self.cfg.gestures.swipe_dist / 2 and not swiped
            self._fist_since = t if recent_palm and calm else None

    def _on_hold(self, pose: Pose | None, t: float, lm: Landmarks) -> list[Command]:
        if pose == Pose.POINT:
            if t < self._freeze_until:
                return []
            p = self._point_filter(t, (lm[8][0], lm[8][1]))
            cmds = self._move_to(self._to_screen_f(p))
            self._update_hover()
            return cmds
        if pose == Pose.PINCH:
            return [] if self._pinch_for_menu else self._drag(t, lm)
        if pose == Pose.TWO:
            return self._scroll(lm)
        if pose == Pose.PALM:
            self._hold(t, lm)
        if pose == Pose.FIST:
            return self._grab(t)
        return []

    # ---------- взмахи ----------

    def _trim_palm_hist(self, t: float) -> None:
        horizon = max(self.cfg.gestures.swipe_window_s, _GRAB_MOTION_WINDOW_S, _STILL_WINDOW_S)
        while self._palm_hist and t - self._palm_hist[0][0] > horizon:
            self._palm_hist.popleft()

    def _check_swipe(self, t: float) -> list[Command]:
        g = self.cfg.gestures
        self._trim_palm_hist(t)
        window = [p for p in self._palm_hist if t - p[0] <= g.swipe_window_s]
        if len(window) < 3:
            return []
        (_, (x0, y0)), (_, (x1, y1)) = window[0], window[-1]
        dx, dy = x1 - x0, y1 - y0
        big, small = max(abs(dx), abs(dy)), min(abs(dx), abs(dy))
        if big < g.swipe_dist or big < g.swipe_axis_ratio * small:
            return []
        # взмах распознан: сбрасываем историю, чтобы он не сработал дважды
        self._palm_hist.clear()
        self._hold_start = None
        self._menu_progress = None
        self._last_swipe_t = t
        if self._menu is not None or t < self._actions_blocked_until:
            return []
        self._actions_blocked_until = t + g.swipe_cooldown_s
        if abs(dy) > abs(dx):
            kind = "minimize" if dy > 0 else "maximize"
        else:
            kind = "prev" if dx < 0 else "next"
        return [WindowAction(kind)]

    # ---------- меню ----------

    def _palm_speed(self, t: float) -> float:
        recent = [p for p in self._palm_hist if t - p[0] <= _STILL_WINDOW_S]
        if len(recent) < 2 or recent[-1][0] - recent[0][0] <= 0:
            return 0.0
        return dist(recent[0][1], recent[-1][1]) / (recent[-1][0] - recent[0][0])

    def _hold(self, t: float, lm: Landmarks) -> None:
        g = self.cfg.gestures
        if self._menu is not None or self._palm_speed(t) >= g.still_speed:
            self._hold_start = None
            self._menu_progress = None
            return
        if self._hold_start is None:
            self._hold_start = t
        elapsed = t - self._hold_start
        progress = elapsed / g.menu_hold_s
        self._menu_progress = min(progress, 1.0) if elapsed >= g.menu_progress_show_s else None
        if progress >= 1.0:
            self._open_menu(t, lm)

    def _open_menu(self, t: float, lm: Landmarks) -> None:
        m = self.cfg.menu
        center = menu.clamp_center(
            self.mapper.to_screen((lm[8][0], lm[8][1])), self.screen, m.radius + m.item_radius
        )
        self._menu = MenuState(
            center=center,
            items=menu.layout(center, len(m.items), m.radius),
            labels=[item.name for item in m.items],
            hover=None,
            opened_at=t,
        )
        self._hold_start = None
        self._menu_progress = None

    def _update_hover(self) -> None:
        if self._menu is not None and self._cursor is not None:
            hover = menu.hit(self._menu.items, self._cursor, self.cfg.menu.item_radius)
            if hover != self._menu.hover:
                self._menu = replace(self._menu, hover=hover)

    # ---------- «схватить» ----------

    def _remember_palm(self) -> None:
        """Ладонь сменилась другой позой: запоминаем, когда и насколько спокойно она была."""
        if not self._palm_hist:
            return
        t_last, p_last = self._palm_hist[-1]
        self._last_palm_t = t_last
        motion = max(
            (dist(p, p_last) for tt, p in self._palm_hist if t_last - tt <= _GRAB_MOTION_WINDOW_S),
            default=0.0,
        )
        self._last_palm_motion = motion

    def _grab(self, t: float) -> list[Command]:
        g = self.cfg.gestures
        if self._fist_since is None or t - self._fist_since < g.grab_hold_s:
            return []
        self._fist_since = None
        self._last_palm_t = None
        if self._menu is not None:
            self._menu = None
            return []
        if t < self._actions_blocked_until:
            return []
        self._actions_blocked_until = t + g.grab_cooldown_s
        return [WindowAction("close")]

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
