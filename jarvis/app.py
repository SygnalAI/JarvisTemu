"""Склейка: камера → MediaPipe → движок → Windows, а Tk рисует оверлей и окно камеры."""

from __future__ import annotations

import sys
import threading
import time
import traceback
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .config import CameraConfig, Config, ConfigError, load_config
from .engine import Engine, EngineState
from .executor import Executor
from .tracker import ModelError, draw_hand, ensure_model

ROOT = Path(__file__).resolve().parent.parent
CAMERA_LOST_S = 2.0


class CameraError(Exception):
    """Камера не открылась."""


def open_camera(cfg: CameraConfig) -> cv2.VideoCapture:
    backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
    cap = cv2.VideoCapture(cfg.index, backend)
    ok = cap.isOpened()
    if ok:
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg.height)
        ok, _ = cap.read()
    if not ok:
        cap.release()
        raise CameraError(
            f"Камера {cfg.index} не найдена. Проверь, что она подключена и не занята другой "
            f"программой (Zoom, Discord, браузер), или поменяй camera.index в config.yaml"
        )
    return cap


@dataclass(frozen=True)
class Snapshot:
    frame_bgr: np.ndarray
    state: EngineState
    toast: str | None
    toast_id: int  # растёт при каждой новой подсказке


class Worker(threading.Thread):
    """Поток камеры: кадр → точки руки → команды → Windows. Отдаёт снимок для отрисовки."""

    def __init__(self, cfg: Config, cap, tracker, engine: Engine, executor: Executor, clock=time.monotonic):
        super().__init__(daemon=True, name="jarvis-camera")
        self.cfg = cfg
        self.cap = cap
        self.tracker = tracker
        self.engine = engine
        self.executor = executor
        self.clock = clock
        self._lock = threading.Lock()
        self._latest: Snapshot | None = None
        self._stop_event = threading.Event()
        self._pause_requests = 0
        self._toast: str | None = None
        self._toast_id = 0
        self._last_ms = -1
        self._last_frame_t: float | None = None

    @property
    def latest(self) -> Snapshot | None:
        with self._lock:
            return self._latest

    def toggle_pause(self) -> None:
        """Можно звать из любого потока (горячая клавиша): применится в потоке камеры."""
        with self._lock:
            self._pause_requests += 1

    def stop(self) -> None:
        self._stop_event.set()

    def _say(self, text: str | None) -> None:
        if text:
            self._toast = text
            self._toast_id += 1

    def _apply_pause_requests(self) -> None:
        with self._lock:
            n, self._pause_requests = self._pause_requests, 0
        for _ in range(n):
            paused = not self.engine.state.paused
            for cmd in self.engine.set_paused(paused):
                self.executor.run(cmd)
            self._say("Пауза" if paused else "Продолжаю")

    def step(self) -> bool:
        """Один кадр. False — кадра нет (камера отвалилась)."""
        ok, frame = self.cap.read()
        t = self.clock()
        if not ok or frame is None:
            if self._last_frame_t is not None and t - self._last_frame_t > CAMERA_LOST_S:
                self._say("Камера не отвечает")
                self._last_frame_t = t
            return False
        self._last_frame_t = t
        frame = cv2.flip(frame, 1)
        t_ms = max(int(t * 1000), self._last_ms + 1)  # MediaPipe требует строго растущее время
        self._last_ms = t_ms
        lm = self.tracker.detect(frame, t_ms)

        self._apply_pause_requests()
        for cmd in self.engine.update(t, lm):
            try:
                self._say(self.executor.run(cmd))
            except Exception:  # одна неудачная команда не должна ронять Джарвиса
                traceback.print_exc()

        state = self.engine.state
        if lm is not None:
            draw_hand(frame, lm, (0, 145, 255) if state.pinching else (255, 229, 0))
        with self._lock:
            self._latest = Snapshot(frame, state, self._toast, self._toast_id)
        return True

    def run(self) -> None:
        while not self._stop_event.is_set():
            if not self.step():
                time.sleep(0.05)
        self.cap.release()


def _make_platform():
    if sys.platform == "win32":
        from .platform_win import WinPlatform

        return WinPlatform()
    from .platform_fake import FakePlatform

    print("Внимание: это не Windows — окна и мышь не трогаю, только показываю жесты.", file=sys.stderr)
    return FakePlatform()


def _start_hotkey(hotkey: str, callback):
    try:
        from pynput import keyboard

        listener = keyboard.GlobalHotKeys({hotkey: callback})
        listener.start()
        return listener
    except Exception as e:  # pynput может не запуститься без рабочего стола
        print(f"Горячая клавиша паузы не работает: {e}", file=sys.stderr)
        return None


def main(argv: list[str] | None = None) -> int:
    try:
        cfg = load_config(ROOT / "config.yaml")
        print("Загружаю модель руки…")
        model = ensure_model(ROOT / "models" / "hand_landmarker.task")
        print("Включаю камеру…")
        cap = open_camera(cfg.camera)
    except (ConfigError, ModelError, CameraError) as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 1

    from . import tracker as tracker_mod

    try:
        tracker = tracker_mod.HandTracker(model)
    except Exception as e:  # например, не грузится библиотека MediaPipe
        cap.release()
        print(f"Ошибка: не удалось запустить MediaPipe: {e}", file=sys.stderr)
        return 1

    platform = _make_platform()  # до Tk: включает DPI-awareness
    screen = platform.screen_size()
    engine = Engine(cfg, screen)
    worker = Worker(cfg, cap, tracker, engine, Executor(platform, cfg.menu.items))

    import tkinter as tk

    from .overlay import CameraWindow, Overlay

    root = tk.Tk()
    overlay = Overlay(root, screen, cfg.menu.item_radius)
    cam = CameraWindow(root, on_close=root.destroy)
    platform.set_own_windows(overlay.hwnds() | cam.hwnds())
    hotkey = _start_hotkey(cfg.hotkey, worker.toggle_pause)

    def tick() -> None:
        snap = worker.latest
        if snap is not None:
            overlay.render(snap.state, snap.toast, snap.toast_id)
            cam.show(snap.frame_bgr, snap.state)
        root.after(15, tick)

    worker.start()
    print("Джарвис запущен. Пауза — Ctrl+Alt+J, выход — закрыть окно камеры.")
    root.after(15, tick)
    try:
        root.mainloop()
    finally:
        worker.stop()
        worker.join(timeout=2)
        tracker.close()
        if hotkey is not None:
            hotkey.stop()
    return 0
