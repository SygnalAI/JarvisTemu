from pathlib import Path

import pytest

from jarvis.config import ConfigError, MenuItem, load_config

ROOT = Path(__file__).resolve().parent.parent


def _write(tmp_path, text):
    p = tmp_path / "config.yaml"
    p.write_text(text, encoding="utf-8")
    return p


def test_defaults_when_no_file():
    cfg = load_config(None)
    assert cfg.gestures.swipe_dist == 0.18
    assert len(cfg.menu.items) == 6
    assert cfg.menu.items[0] == MenuItem("Браузер", "https://ya.ru")
    assert cfg.hotkey == "<ctrl>+<alt>+j"


def test_missing_file_gives_defaults(tmp_path):
    assert load_config(tmp_path / "nope.yaml") == load_config(None)


def test_partial_override(tmp_path):
    cfg = load_config(_write(tmp_path, "gestures:\n  swipe_dist: 0.25\n"))
    assert cfg.gestures.swipe_dist == 0.25
    assert cfg.gestures.menu_hold_s == 1.0
    assert cfg.camera.index == 0


def test_unknown_key_raises(tmp_path):
    with pytest.raises(ConfigError, match="swip_dist"):
        load_config(_write(tmp_path, "gestures:\n  swip_dist: 1\n"))


def test_unknown_section_raises(tmp_path):
    with pytest.raises(ConfigError, match="gesturez"):
        load_config(_write(tmp_path, "gesturez:\n  swipe_dist: 1\n"))


def test_bad_yaml_raises(tmp_path):
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, "a: [1,"))


def test_menu_items_override(tmp_path):
    cfg = load_config(
        _write(
            tmp_path,
            "menu:\n  items:\n    - {name: Steam, run: 'C:\\Steam\\steam.exe'}\n",
        )
    )
    assert cfg.menu.items == (MenuItem("Steam", "C:\\Steam\\steam.exe"),)
    assert cfg.menu.radius == 170


def test_shipped_config_yaml_loads():
    assert load_config(ROOT / "config.yaml") == load_config(None)
