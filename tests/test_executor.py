import sys

import pytest

from jarvis.commands import Launch, MouseDown, MouseUp, MoveCursor, Scroll, WindowAction
from jarvis.config import DEFAULT_ITEMS
from jarvis.executor import Executor
from jarvis.platform_fake import FakePlatform


@pytest.fixture
def fake():
    return FakePlatform()


@pytest.fixture
def ex(fake):
    return Executor(fake, DEFAULT_ITEMS)


@pytest.mark.parametrize(
    "kind,call,toast",
    [
        ("minimize", ("minimize_active",), "Свёрнуто"),
        ("maximize", ("maximize_active",), "Развёрнуто"),
        ("prev", ("switch_window", False), "Переключение окна"),
        ("next", ("switch_window", True), "Переключение окна"),
        ("close", ("close_active",), "Закрываю окно"),
    ],
)
def test_window_actions(fake, ex, kind, call, toast):
    assert ex.run(WindowAction(kind)) == toast
    assert fake.calls == [call]


def test_launch_reports(fake, ex):
    assert ex.run(Launch(0)) == "Открываю: Браузер"
    assert fake.calls == [("launch", "https://ya.ru")]


def test_launch_failure_toast(fake, ex):
    fake.fail_launch = True
    assert ex.run(Launch(2)) == "Не удалось открыть: Telegram"


def test_launch_out_of_range_is_ignored(fake, ex):
    assert ex.run(Launch(99)) is None
    assert fake.calls == []


def test_protected_window_no_toast(fake, ex):
    fake.protected = True
    assert ex.run(WindowAction("close")) is None
    assert ex.run(WindowAction("minimize")) is None


def test_pointer_commands_pass_through(fake, ex):
    for cmd in (MoveCursor(10, 20), MouseDown(), MouseUp(), Scroll(-2)):
        assert ex.run(cmd) is None
    assert fake.calls == [("move_cursor", 10, 20), ("mouse_down",), ("mouse_up",), ("scroll", -2)]


def test_fake_screen_size():
    assert FakePlatform((1280, 720)).screen_size() == (1280, 720)


def test_win_module_imports_on_any_os():
    import jarvis.platform_win as pw

    assert "Progman" in pw.PROTECTED_CLASSES
    if sys.platform != "win32":
        with pytest.raises(RuntimeError):
            pw.WinPlatform()
