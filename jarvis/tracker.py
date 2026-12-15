"""MediaPipe Hand Landmarker: кадр → 21 точка руки. Плюс скачивание модели и рисование «скелета»."""

from __future__ import annotations

import hashlib
import os
import urllib.request
from pathlib import Path

import numpy as np

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)
MODEL_SHA256 = "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1"

# Стандартные связи 21 точки руки (как в MediaPipe)
HAND_CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (0, 17), (17, 18), (18, 19), (19, 20),
)


class ModelError(Exception):
    """Не удалось получить файл модели руки."""


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_model(path: Path, url: str = MODEL_URL, sha256: str = MODEL_SHA256) -> Path:
    """Возвращает путь к проверенной модели, при необходимости скачивая её."""
    path = Path(path)
    if path.exists() and _sha256(path) == sha256:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    try:
        with urllib.request.urlopen(url, timeout=60) as resp, open(part, "wb") as out:
            for chunk in iter(lambda: resp.read(1 << 20), b""):
                out.write(chunk)
        if _sha256(part) != sha256:
            raise ModelError("Не удалось скачать модель руки: файл повреждён (не совпала контрольная сумма)")
        os.replace(part, path)
        return path
    except ModelError:
        raise
    except (OSError, ValueError) as e:
        raise ModelError(
            f"Не удалось скачать модель руки: {e}. Проверь интернет — модель нужна один раз "
            f"(~8 МБ), или скачай вручную {url} и положи в {path}"
        ) from e
    finally:
        part.unlink(missing_ok=True)


class HandTracker:
    """Обёртка над MediaPipe HandLandmarker в режиме видео (одна рука)."""

    def __init__(self, model_path: Path, min_conf: float = 0.5):
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision

        self._mp = mp
        opts = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(model_path)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=min_conf,
            min_hand_presence_confidence=min_conf,
            min_tracking_confidence=min_conf,
        )
        self._lm = vision.HandLandmarker.create_from_options(opts)

    def detect(self, frame_bgr: np.ndarray, t_ms: int) -> list[list[float]] | None:
        """Кадр уже должен быть отражён. t_ms должен строго расти от кадра к кадру."""
        rgb = np.ascontiguousarray(frame_bgr[:, :, ::-1])
        img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        result = self._lm.detect_for_video(img, int(t_ms))
        if not result.hand_landmarks:
            return None
        return [[p.x, p.y, p.z] for p in result.hand_landmarks[0]]

    def close(self) -> None:
        self._lm.close()

    def __enter__(self) -> "HandTracker":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def draw_hand(frame_bgr: np.ndarray, lm, color=(255, 200, 0)) -> None:
    """Рисует светящийся «скелет» руки поверх кадра."""
    import cv2

    h, w = frame_bgr.shape[:2]
    pts = [(int(p[0] * w), int(p[1] * h)) for p in lm]
    for a, b in HAND_CONNECTIONS:
        cv2.line(frame_bgr, pts[a], pts[b], color, 2, cv2.LINE_AA)
    for i, p in enumerate(pts):
        cv2.circle(frame_bgr, p, 5 if i in (4, 8, 12, 16, 20) else 3, (255, 255, 255), -1, cv2.LINE_AA)
