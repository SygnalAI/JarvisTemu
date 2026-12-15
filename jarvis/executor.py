"""Выполняет команды движка через платформу и говорит, какую подсказку показать."""

from __future__ import annotations

from .commands import Command, Launch, MouseDown, MouseUp, MoveCursor, Scroll, WindowAction
from .config import MenuItem
from .platform_base import Platform


class Executor:
    def __init__(self, platform: Platform, items: tuple[MenuItem, ...]):
        self.platform = platform
        self.items = items

    def run(self, cmd: Command) -> str | None:
        p = self.platform
        if isinstance(cmd, MoveCursor):
            p.move_cursor(cmd.x, cmd.y)
        elif isinstance(cmd, MouseDown):
            p.mouse_down()
        elif isinstance(cmd, MouseUp):
            p.mouse_up()
        elif isinstance(cmd, Scroll):
            p.scroll(cmd.clicks)
        elif isinstance(cmd, WindowAction):
            return self._window(cmd.kind)
        elif isinstance(cmd, Launch):
            return self._launch(cmd.index)
        return None

    def _window(self, kind: str) -> str | None:
        p = self.platform
        if kind == "minimize":
            return "Свёрнуто" if p.minimize_active() else None
        if kind == "maximize":
            return "Развёрнуто" if p.maximize_active() else None
        if kind == "close":
            return "Закрываю окно" if p.close_active() else None
        p.switch_window(backwards=kind == "next")
        return "Переключение окна"

    def _launch(self, index: int) -> str | None:
        if not 0 <= index < len(self.items):
            return None
        item = self.items[index]
        try:
            self.platform.launch(item.run)
        except OSError:
            return f"Не удалось открыть: {item.name}"
        return f"Открываю: {item.name}"
