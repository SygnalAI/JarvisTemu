import hashlib
import json
import urllib.request
from pathlib import Path

import numpy as np
import pytest

from jarvis.tracker import MODEL_SHA256, ModelError, draw_hand, ensure_model

ROOT = Path(__file__).resolve().parent.parent
MODEL = ROOT / "models" / "hand_landmarker.task"
HANDS = json.loads((Path(__file__).parent / "fixtures" / "hands.json").read_text())


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_ensure_model_downloads_and_verifies(tmp_path):
    src = tmp_path / "src.bin"
    src.write_bytes(b"model-bytes")
    dst = tmp_path / "models" / "m.task"
    assert ensure_model(dst, src.as_uri(), _sha(b"model-bytes")) == dst
    assert dst.read_bytes() == b"model-bytes"


def test_ensure_model_bad_hash_raises(tmp_path):
    src = tmp_path / "src.bin"
    src.write_bytes(b"wrong")
    dst = tmp_path / "m.task"
    with pytest.raises(ModelError, match="Не удалось скачать модель"):
        ensure_model(dst, src.as_uri(), _sha(b"right"))
    assert not dst.exists()
    assert not dst.with_suffix(".part").exists()


def test_ensure_model_unreachable_raises(tmp_path):
    with pytest.raises(ModelError, match="Не удалось скачать модель"):
        ensure_model(tmp_path / "m.task", "http://127.0.0.1:9/x", "0" * 64)


def test_ensure_model_existing_ok(tmp_path):
    dst = tmp_path / "m.task"
    dst.write_bytes(b"cached")
    assert ensure_model(dst, "http://127.0.0.1:9/never", _sha(b"cached")) == dst


def test_ensure_model_replaces_corrupt_file(tmp_path):
    dst = tmp_path / "m.task"
    dst.write_bytes(b"corrupt")
    src = tmp_path / "src.bin"
    src.write_bytes(b"good")
    ensure_model(dst, src.as_uri(), _sha(b"good"))
    assert dst.read_bytes() == b"good"


def test_draw_hand_draws_on_frame():
    frame = np.zeros((480, 640, 3), np.uint8)
    draw_hand(frame, HANDS["victory"][0])
    assert frame.any()


@pytest.fixture(scope="module")
def tracker():
    pytest.importorskip("mediapipe")
    try:
        ensure_model(MODEL)
    except ModelError as e:
        pytest.skip(str(e))
    from jarvis.tracker import HandTracker

    try:
        t = HandTracker(MODEL)
    except OSError as e:  # например, нет libEGL на Linux-сервере
        pytest.skip(f"MediaPipe не запускается здесь: {e}")
    yield t
    t.close()


def test_tracker_blank_frame_returns_none(tracker):
    assert tracker.detect(np.zeros((480, 640, 3), np.uint8), 0) is None


def test_tracker_finds_hand_in_photo(tracker, tmp_path):
    cv2 = pytest.importorskip("cv2")
    img = tmp_path / "victory.jpg"
    try:
        urllib.request.urlretrieve("https://storage.googleapis.com/mediapipe-assets/victory.jpg", img)
    except OSError as e:
        pytest.skip(f"нет сети: {e}")
    lm = tracker.detect(cv2.imread(str(img)), 33)
    assert lm is not None and len(lm) == 21
    assert all(len(p) == 3 for p in lm)
