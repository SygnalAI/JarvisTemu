import numpy as np
import pytest

from handgen import hand
from jarvis import app
from jarvis.config import CameraConfig, Config
from jarvis.engine import Engine
from jarvis.executor import Executor
from jarvis.platform_fake import FakePlatform


def test_open_camera_missing_raises():
    with pytest.raises(app.CameraError, match="Камера 99 не найдена"):
        app.open_camera(CameraConfig(index=99))


def test_main_returns_1_on_camera_error(monkeypatch, capsys):
    def boom(_cfg):
        raise app.CameraError("Камера 0 не найдена. Проверь подключение")

    monkeypatch.setattr(app, "ensure_model", lambda *a, **k: "model.task")
    monkeypatch.setattr(app, "open_camera", boom)
    assert app.main([]) == 1
    assert "Камера 0 не найдена" in capsys.readouterr().err


class FakeCapture:
    def __init__(self, n):
        self.n = n

    def read(self):
        if self.n <= 0:
            return False, None
        self.n -= 1
        return True, np.zeros((480, 640, 3), np.uint8)

    def release(self):
        pass


class FakeTracker:
    def __init__(self):
        self.stamps = []

    def detect(self, frame, t_ms):
        self.stamps.append(t_ms)
        return hand("point", (0.5, 0.45))


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        self.t += 1 / 30
        return self.t


def make_worker(frames=3):
    cfg = Config()
    fake = FakePlatform()
    tracker = FakeTracker()
    worker = app.Worker(cfg, FakeCapture(frames), tracker, Engine(cfg, fake.screen_size()),
                        Executor(fake, cfg.menu.items), clock=Clock())
    return worker, fake, tracker


def test_worker_moves_cursor_with_fakes():
    worker, fake, tracker = make_worker()
    for _ in range(3):
        assert worker.step() is True
    assert any(c[0] == "move_cursor" for c in fake.calls)
    snap = worker.latest
    assert snap.state.cursor is not None
    assert snap.frame_bgr.shape == (480, 640, 3)
    assert tracker.stamps == sorted(set(tracker.stamps))  # строго растут


def test_worker_step_without_frame_returns_false():
    worker, _, _ = make_worker(frames=0)
    assert worker.step() is False


def test_worker_toggle_pause_shows_toast():
    worker, fake, _ = make_worker(frames=5)
    worker.toggle_pause()
    worker.step()
    assert worker.latest.state.paused is True
    assert worker.latest.toast == "Пауза"
    assert not any(c[0] == "move_cursor" for c in fake.calls)
    worker.toggle_pause()
    worker.step()
    assert worker.latest.toast == "Продолжаю"
    assert worker.latest.toast_id == 2


def test_main_returns_1_when_mediapipe_fails(monkeypatch, capsys):
    import jarvis.tracker

    def broken(*a, **k):
        raise OSError("libEGL.so.1: cannot open shared object file")

    monkeypatch.setattr(app, "ensure_model", lambda *a, **k: "model.task")
    monkeypatch.setattr(app, "open_camera", lambda _cfg: FakeCapture(1))
    monkeypatch.setattr(jarvis.tracker, "HandTracker", broken)
    assert app.main([]) == 1
    assert "MediaPipe" in capsys.readouterr().err


def test_worker_thread_stops_and_joins():
    worker, _, _ = make_worker(frames=1000)
    worker.start()
    worker.stop()
    worker.join(timeout=2)
    assert not worker.is_alive()


def test_worker_survives_exception_in_frame():
    import time

    worker, fake, tracker = make_worker(frames=1000)
    original = tracker.detect
    calls = {"n": 0}

    def flaky(frame, t_ms):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("сбой MediaPipe на одном кадре")
        return original(frame, t_ms)

    tracker.detect = flaky
    worker.start()
    deadline = time.monotonic() + 2
    while worker.latest is None and time.monotonic() < deadline:
        time.sleep(0.01)
    assert worker.is_alive()
    worker.stop()
    worker.join(timeout=2)
    assert worker.latest is not None
