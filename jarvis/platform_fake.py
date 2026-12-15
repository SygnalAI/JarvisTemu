"""Платформа-заглушка: ничего не делает, только записывает вызовы (для тестов и не-Windows)."""

from __future__ import annotations


class FakePlatform:
    def __init__(self, screen: tuple[int, int] = (1920, 1080)):
        self._screen = screen
        self.calls: list[tuple] = []
        self.protected = False
        self.fail_launch = False

    def screen_size(self) -> tuple[int, int]:
        return self._screen

    def move_cursor(self, x: int, y: int) -> None:
        self.calls.append(("move_cursor", x, y))

    def mouse_down(self) -> None:
        self.calls.append(("mouse_down",))

    def mouse_up(self) -> None:
        self.calls.append(("mouse_up",))

    def scroll(self, clicks: int) -> None:
        self.calls.append(("scroll", clicks))

    def _window(self, name: str) -> bool:
        if self.protected:
            return False
        self.calls.append((name,))
        return True

    def minimize_active(self) -> bool:
        return self._window("minimize_active")

    def maximize_active(self) -> bool:
        return self._window("maximize_active")

    def close_active(self) -> bool:
        return self._window("close_active")

    def switch_window(self, backwards: bool) -> None:
        self.calls.append(("switch_window", backwards))

    def launch(self, target: str) -> None:
        if self.fail_launch:
            raise OSError("not found")
        self.calls.append(("launch", target))

    def set_own_windows(self, hwnds: set[int]) -> None:
        self.calls.append(("set_own_windows", frozenset(hwnds)))
