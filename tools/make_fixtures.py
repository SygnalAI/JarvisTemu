"""Снимает 21 точку руки с фотографий и сохраняет в JSON для тестов.

Использование:
    python tools/make_fixtures.py <папка_с_фото> <hand_landmarker.task> <out.json>

Фото — тестовые изображения MediaPipe:
https://storage.googleapis.com/mediapipe-assets/<имя>.jpg
"""

import json
import sys
from pathlib import Path

import mediapipe as mp
from mediapipe.tasks.python import BaseOptions, vision

NAMES = [
    "fist",
    "pointing_up",
    "pointing_up_rotated",
    "victory",
    "thumb_up",
    "right_hands",
    "left_hands",
]


def main(image_dir: str, model: str, out: str) -> None:
    opts = vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=model),
        running_mode=vision.RunningMode.IMAGE,
        num_hands=2,
    )
    result = {}
    with vision.HandLandmarker.create_from_options(opts) as lm:
        for name in NAMES:
            img = mp.Image.create_from_file(str(Path(image_dir) / f"{name}.jpg"))
            r = lm.detect(img)
            result[name] = [
                [[round(p.x, 5), round(p.y, 5), round(p.z, 5)] for p in hand]
                for hand in r.hand_landmarks
            ]
            print(name, len(result[name]), "hand(s)")
    Path(out).write_text(json.dumps(result, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:4])
