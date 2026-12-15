"""Настройки Джарвиса: значения по умолчанию + config.yaml поверх них."""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


class ConfigError(Exception):
    """Ошибка в config.yaml — сообщение на русском, с именем ключа."""


@dataclass(frozen=True)
class CameraConfig:
    index: int = 0
    width: int = 640
    height: int = 480


@dataclass(frozen=True)
class ZoneConfig:
    """Часть кадра (0..1), которая растягивается на весь экран."""

    x0: float = 0.2
    x1: float = 0.8
    y0: float = 0.1  # кончик пальца у верха кадра — верх экрана
    y1: float = 0.5  # низ экрана достаётся, пока запястье ещё в кадре


@dataclass(frozen=True)
class CursorConfig:
    min_cutoff: float = 1.0
    beta: float = 0.5
    click_freeze_s: float = 0.15


@dataclass(frozen=True)
class PoseConfig:
    extend_ratio: float = 1.1
    thumb_ratio: float = 0.6
    pinch_on: float = 0.35
    pinch_off: float = 0.5
    pinch_index_min: float = 0.85
    pose_frames: int = 3


@dataclass(frozen=True)
class GestureConfig:
    swipe_dist: float = 0.18
    swipe_window_s: float = 0.35
    swipe_axis_ratio: float = 2.0
    swipe_cooldown_s: float = 0.8
    menu_hold_s: float = 1.0
    menu_progress_show_s: float = 0.3
    still_speed: float = 0.15
    grab_window_s: float = 0.5
    grab_hold_s: float = 0.2
    grab_cooldown_s: float = 1.5
    scroll_step: float = 0.04


@dataclass(frozen=True)
class MenuItem:
    name: str
    run: str


DEFAULT_ITEMS: tuple[MenuItem, ...] = (
    MenuItem("Браузер", "https://ya.ru"),
    MenuItem("Проводник", "explorer.exe"),
    MenuItem("Telegram", r"%APPDATA%\Telegram Desktop\Telegram.exe"),
    MenuItem("Музыка", "https://music.yandex.ru"),
    MenuItem("Блокнот", "notepad.exe"),
    MenuItem("Калькулятор", "calc.exe"),
)


@dataclass(frozen=True)
class MenuConfig:
    radius: int = 170
    item_radius: int = 60
    timeout_s: float = 8.0
    lost_close_s: float = 2.0
    items: tuple[MenuItem, ...] = DEFAULT_ITEMS


@dataclass(frozen=True)
class Config:
    camera: CameraConfig = field(default_factory=CameraConfig)
    zone: ZoneConfig = field(default_factory=ZoneConfig)
    cursor: CursorConfig = field(default_factory=CursorConfig)
    poses: PoseConfig = field(default_factory=PoseConfig)
    gestures: GestureConfig = field(default_factory=GestureConfig)
    menu: MenuConfig = field(default_factory=MenuConfig)
    hotkey: str = "<ctrl>+<alt>+j"


def _parse_items(raw: Any) -> tuple[MenuItem, ...]:
    if not isinstance(raw, list) or not raw:
        raise ConfigError("menu.items: должен быть непустой список пунктов {name, run}")
    items = []
    for i, entry in enumerate(raw, 1):
        if not isinstance(entry, dict) or set(entry) != {"name", "run"}:
            raise ConfigError(f"menu.items, пункт {i}: нужны ровно два поля — name и run")
        items.append(MenuItem(str(entry["name"]), str(entry["run"])))
    return tuple(items)


def _merge_section(default: Any, raw: Any, name: str) -> Any:
    if not isinstance(raw, dict):
        raise ConfigError(f"{name}: ожидался набор настроек (ключ: значение)")
    known = {f.name: f for f in dataclasses.fields(default)}
    updates: dict[str, Any] = {}
    for key, value in raw.items():
        if key not in known:
            raise ConfigError(f"{name}.{key}: неизвестная настройка (опечатка?)")
        if name == "menu" and key == "items":
            updates[key] = _parse_items(value)
            continue
        current = getattr(default, key)
        if isinstance(current, bool) or not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ConfigError(f"{name}.{key}: ожидалось число, а указано {value!r}")
        updates[key] = int(value) if isinstance(current, int) else float(value)
    return dataclasses.replace(default, **updates)


def load_config(path: Path | None) -> Config:
    """Значения по умолчанию, поверх которых накладывается YAML-файл (если он есть)."""
    cfg = Config()
    if path is None or not Path(path).exists():
        return cfg
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ConfigError(f"config.yaml не читается: {e}") from e
    if not isinstance(raw, dict):
        raise ConfigError("config.yaml: ожидался набор разделов (camera, zone, ...)")
    updates: dict[str, Any] = {}
    for section, value in raw.items():
        if section == "hotkey":
            if not isinstance(value, str):
                raise ConfigError("hotkey: ожидалась строка вида <ctrl>+<alt>+j")
            updates["hotkey"] = value
        elif section in {f.name for f in dataclasses.fields(Config)}:
            updates[section] = _merge_section(getattr(cfg, section), value, section)
        else:
            raise ConfigError(f"{section}: неизвестный раздел настроек (опечатка?)")
    return dataclasses.replace(cfg, **updates)
