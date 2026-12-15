"""Команды, которые движок жестов отдаёт исполнителю."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Union


@dataclass(frozen=True)
class MoveCursor:
    x: int
    y: int


@dataclass(frozen=True)
class MouseDown:
    pass


@dataclass(frozen=True)
class MouseUp:
    pass


@dataclass(frozen=True)
class Scroll:
    clicks: int  # > 0 — вверх


WindowKind = Literal["minimize", "maximize", "prev", "next", "close"]


@dataclass(frozen=True)
class WindowAction:
    kind: WindowKind


@dataclass(frozen=True)
class Launch:
    index: int  # номер пункта меню


Command = Union[MoveCursor, MouseDown, MouseUp, Scroll, WindowAction, Launch]
