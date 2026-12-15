"""Геометрия круглого меню: где стоят пункты и в какой попал курсор."""

from __future__ import annotations

import math


def layout(center: tuple[int, int], n: int, radius: int) -> list[tuple[int, int]]:
    """Пункты по окружности: первый сверху, дальше по часовой стрелке."""
    cx, cy = center
    pts = []
    for i in range(n):
        a = -math.pi / 2 + 2 * math.pi * i / n
        pts.append((round(cx + radius * math.cos(a)), round(cy + radius * math.sin(a))))
    return pts


def clamp_center(center: tuple[int, int], screen: tuple[int, int], margin: int) -> tuple[int, int]:
    """Сдвигает центр так, чтобы меню целиком влезло на экран."""
    w, h = screen
    x = min(max(center[0], margin), w - 1 - margin)
    y = min(max(center[1], margin), h - 1 - margin)
    return x, y


def hit(items: list[tuple[int, int]], p: tuple[int, int], item_radius: int) -> int | None:
    """Номер ближайшего пункта, если курсор внутри его круга."""
    best, best_d = None, float(item_radius)
    for i, (x, y) in enumerate(items):
        d = math.hypot(p[0] - x, p[1] - y)
        if d <= best_d:
            best, best_d = i, d
    return best
