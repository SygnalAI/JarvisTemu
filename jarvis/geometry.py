"""Чистая геометрия: расстояния, перевод «кадр → экран», сглаживание курсора."""

from __future__ import annotations

import math
from typing import Sequence

from .config import ZoneConfig

Point = tuple[float, float]


def dist(a: Sequence[float], b: Sequence[float]) -> float:
    """Расстояние на плоскости кадра (z не учитывается)."""
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


class ZoneMapper:
    """Растягивает активную зону кадра на весь экран."""

    def __init__(self, zone: ZoneConfig, screen: tuple[int, int]):
        self.zone = zone
        self.w, self.h = screen

    def scale(self) -> tuple[float, float]:
        z = self.zone
        return (self.w - 1) / (z.x1 - z.x0), (self.h - 1) / (z.y1 - z.y0)

    def to_screen(self, p: Point) -> tuple[int, int]:
        sx, sy = self.scale()
        x = _clamp((p[0] - self.zone.x0) * sx, 0, self.w - 1)
        y = _clamp((p[1] - self.zone.y0) * sy, 0, self.h - 1)
        return round(x), round(y)


class _LowPass:
    def __init__(self) -> None:
        self.y: float | None = None

    def __call__(self, x: float, alpha: float) -> float:
        self.y = x if self.y is None else alpha * x + (1 - alpha) * self.y
        return self.y


def _alpha(cutoff: float, dt: float) -> float:
    tau = 1.0 / (2 * math.pi * cutoff)
    return 1.0 / (1.0 + tau / dt)


class _OneEuro1D:
    def __init__(self, min_cutoff: float, beta: float, d_cutoff: float):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.x, self.dx = _LowPass(), _LowPass()
        self.last: float | None = None

    def __call__(self, dt: float, value: float) -> float:
        if self.last is None or dt <= 0:
            self.last = value
            self.dx.y = 0.0
            self.x.y = value
            return value
        deriv = self.dx((value - self.last) / dt, _alpha(self.d_cutoff, dt))
        cutoff = self.min_cutoff + self.beta * abs(deriv)
        self.last = value
        return self.x(value, _alpha(cutoff, dt))


class OneEuroFilter:
    """Фильтр 1€ (Casiez и др., 2012): почти не дрожит в покое и не отстаёт в движении."""

    def __init__(self, min_cutoff: float, beta: float, d_cutoff: float = 1.0):
        self._args = (min_cutoff, beta, d_cutoff)
        self.reset()

    def reset(self) -> None:
        self._fx = _OneEuro1D(*self._args)
        self._fy = _OneEuro1D(*self._args)
        self._t: float | None = None

    def __call__(self, t: float, p: Point) -> Point:
        dt = 0.0 if self._t is None else t - self._t
        self._t = t
        return self._fx(dt, p[0]), self._fy(dt, p[1])
