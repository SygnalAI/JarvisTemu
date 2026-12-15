from types import SimpleNamespace

import pytest

from jarvis.hotkey import HotkeyMatcher, key_token, parse_hotkey


def test_parse_default_hotkey():
    assert parse_hotkey("<ctrl>+<alt>+j") == (frozenset({"ctrl", "alt"}), 0x4A)


def test_parse_function_key_and_digit():
    assert parse_hotkey("<shift>+<f12>") == (frozenset({"shift"}), 0x7B)
    assert parse_hotkey("<ctrl>+5") == (frozenset({"ctrl"}), ord("5"))


@pytest.mark.parametrize("bad", ["", "<ctrl>+<alt>", "<ctrl>+jj", "<hyper>+j"])
def test_parse_rejects_bad(bad):
    with pytest.raises(ValueError):
        parse_hotkey(bad)


def test_matcher_fires_once_per_press():
    m = HotkeyMatcher("<ctrl>+<alt>+j")
    assert m.press("ctrl") is False
    assert m.press("alt") is False
    assert m.press(0x4A) is True
    assert m.press(0x4A) is False  # автоповтор, пока держишь
    m.release(0x4A)
    assert m.press(0x4A) is True


def test_matcher_needs_exact_modifiers():
    m = HotkeyMatcher("<ctrl>+<alt>+j")
    m.press("ctrl")
    assert m.press(0x4A) is False
    m.press("alt")
    m.press("shift")
    assert m.press(0x4A) is False


def test_key_token_uses_vk_not_char():
    """На русской раскладке J даёт букву «о», но код клавиши тот же."""
    assert key_token(SimpleNamespace(vk=0x4A, char="о")) == 0x4A


def test_key_token_modifiers():
    for name, token in [("ctrl_l", "ctrl"), ("ctrl_r", "ctrl"), ("alt_l", "alt"), ("alt_gr", "alt"),
                        ("shift", "shift"), ("cmd", "cmd")]:
        assert key_token(SimpleNamespace(name=name, value=SimpleNamespace(vk=1))) == token


def test_key_token_special_key_vk():
    assert key_token(SimpleNamespace(name="f12", value=SimpleNamespace(vk=0x7B))) == 0x7B
