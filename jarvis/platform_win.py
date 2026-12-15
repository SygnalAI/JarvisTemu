"""Настоящее управление Windows: мышь, клавиши, окна, запуск программ.

Окна — через user32 (ctypes), мышь и клавиатура — через pynput.
Модуль импортируется на любой ОС, но WinPlatform работает только на Windows.
"""

from __future__ import annotations

import ctypes
import os
import sys

# Окна, которые никогда не трогаем: рабочий стол и панель задач.
PROTECTED_CLASSES = frozenset({"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"})

SW_MAXIMIZE = 3
SW_MINIMIZE = 6
WM_CLOSE = 0x0010
GA_ROOT = 2


def _user32():
    from ctypes import wintypes

    u = ctypes.WinDLL("user32", use_last_error=True)
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    u.GetAncestor.restype = wintypes.HWND
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.GetSystemMetrics.argtypes = [ctypes.c_int]
    return u


def make_dpi_aware() -> None:
    """Чтобы координаты курсора совпадали с реальными пикселями при масштабе 125–150 %."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def root_hwnd(hwnd: int) -> int:
    """Окно верхнего уровня, которому принадлежит hwnd (для окон Tk)."""
    return _user32().GetAncestor(hwnd, GA_ROOT) or hwnd


class WinPlatform:
    def __init__(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("WinPlatform работает только на Windows")
        make_dpi_aware()
        from pynput import keyboard, mouse

        self._u = _user32()
        self._mouse = mouse.Controller()
        self._button = mouse.Button.left
        self._kb = keyboard.Controller()
        self._Key = keyboard.Key
        self._own: set[int] = set()

    # ---------- экран и мышь ----------

    def screen_size(self) -> tuple[int, int]:
        return self._u.GetSystemMetrics(0), self._u.GetSystemMetrics(1)

    def move_cursor(self, x: int, y: int) -> None:
        self._mouse.position = (x, y)

    def mouse_down(self) -> None:
        self._mouse.press(self._button)

    def mouse_up(self) -> None:
        self._mouse.release(self._button)

    def scroll(self, clicks: int) -> None:
        self._mouse.scroll(0, clicks)

    # ---------- окна ----------

    def set_own_windows(self, hwnds: set[int]) -> None:
        self._own = set(hwnds)

    def _active(self) -> int | None:
        """Активное окно, если его можно трогать; иначе None."""
        hwnd = self._u.GetForegroundWindow()
        if not hwnd:
            return None
        root = self._u.GetAncestor(hwnd, GA_ROOT) or hwnd
        buf = ctypes.create_unicode_buffer(256)
        self._u.GetClassNameW(root, buf, 256)
        if buf.value in PROTECTED_CLASSES or root in self._own:
            return None
        return root

    def minimize_active(self) -> bool:
        hwnd = self._active()
        if hwnd is None:
            return False
        self._u.ShowWindow(hwnd, SW_MINIMIZE)
        return True

    def maximize_active(self) -> bool:
        hwnd = self._active()
        if hwnd is None:
            return False
        self._u.ShowWindow(hwnd, SW_MAXIMIZE)
        return True

    def close_active(self) -> bool:
        """Вежливая просьба закрыться (как крестик): программа сама спросит про сохранение."""
        hwnd = self._active()
        if hwnd is None:
            return False
        self._u.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        return True

    def switch_window(self, backwards: bool) -> None:
        K = self._Key
        with self._kb.pressed(K.alt):
            if backwards:
                with self._kb.pressed(K.shift):
                    self._kb.tap(K.tab)
            else:
                self._kb.tap(K.tab)

    # ---------- запуск ----------

    def launch(self, target: str) -> None:
        os.startfile(os.path.expandvars(target))  # type: ignore[attr-defined]
