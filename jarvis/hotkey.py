"""Горячая клавиша по кодам клавиш, а не по буквам: работает на любой раскладке.

pynput.GlobalHotKeys сравнивает буквы, и на русской раскладке Ctrl+Alt+J
приходит как «о» — не срабатывает. Здесь сравниваются виртуальные коды (VK).
"""

from __future__ import annotations

import sys

_MODS = {"ctrl", "alt", "shift", "cmd"}


def parse_hotkey(spec: str) -> tuple[frozenset[str], int]:
    """'<ctrl>+<alt>+j' → ({'ctrl', 'alt'}, VK_J)."""
    mods: set[str] = set()
    vk: int | None = None
    for part in (p.strip().lower() for p in spec.split("+")):
        if part.startswith("<") and part.endswith(">"):
            name = part[1:-1]
            if name in _MODS:
                mods.add(name)
                continue
            if name.startswith("f") and name[1:].isdigit() and 1 <= int(name[1:]) <= 24:
                key = 0x70 + int(name[1:]) - 1
            else:
                raise ValueError(f"неизвестная клавиша {part} в «{spec}»")
        elif len(part) == 1 and part.isascii() and part.isalnum():
            key = ord(part.upper())
        else:
            raise ValueError(f"не понимаю «{part}» в «{spec}»")
        if vk is not None:
            raise ValueError(f"в «{spec}» больше одной обычной клавиши")
        vk = key
    if vk is None:
        raise ValueError(f"в «{spec}» нет обычной клавиши (только модификаторы)")
    return frozenset(mods), vk


def key_token(key) -> str | int | None:
    """Клавиша pynput → 'ctrl' / 'alt' / 'shift' / 'cmd' или виртуальный код."""
    name = getattr(key, "name", None)
    if name:
        for mod in _MODS:
            if name == mod or name.startswith(mod + "_"):
                return mod
        return getattr(getattr(key, "value", None), "vk", None)
    return getattr(key, "vk", None)


class HotkeyMatcher:
    def __init__(self, spec: str):
        self.mods, self.vk = parse_hotkey(spec)
        self._down_mods: set[str] = set()
        self._fired = False

    def press(self, token) -> bool:
        """True — сочетание только что нажато."""
        if token in _MODS:
            self._down_mods.add(token)
            return False
        if token == self.vk and self._down_mods == self.mods and not self._fired:
            self._fired = True
            return True
        return False

    def release(self, token) -> None:
        if token in _MODS:
            self._down_mods.discard(token)
        if token == self.vk:
            self._fired = False


def start_hotkey(spec: str, callback):
    """Запускает слушатель клавиатуры. None — если не получилось (с объяснением в консоли)."""
    try:
        matcher = HotkeyMatcher(spec)
        from pynput import keyboard

        def on_press(key):
            if matcher.press(key_token(key)):
                callback()

        def on_release(key):
            matcher.release(key_token(key))

        listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        listener.start()
        return listener
    except Exception as e:  # нет рабочего стола, неверная строка в config.yaml и т. п.
        print(f"Горячая клавиша паузы не работает: {e}", file=sys.stderr)
        return None
