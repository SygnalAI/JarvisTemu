import statistics

from jarvis.config import ZoneConfig

ZONE = ZoneConfig(x0=0.2, x1=0.8, y0=0.15, y1=0.75)
from jarvis.geometry import OneEuroFilter, ZoneMapper, dist

SCREEN = (1920, 1080)


def test_dist_uses_xy_only():
    assert dist((0, 0, 5), (3, 4, -7)) == 5.0


def test_zone_center_maps_to_screen_center():
    x, y = ZoneMapper(ZONE, SCREEN).to_screen((0.5, 0.45))
    assert x in (959, 960)
    assert y in (539, 540)


def test_zone_corners():
    m = ZoneMapper(ZONE, SCREEN)
    assert m.to_screen((0.2, 0.15)) == (0, 0)
    assert m.to_screen((0.8, 0.75)) == (1919, 1079)


def test_outside_frame_clamps():
    m = ZoneMapper(ZONE, SCREEN)
    assert m.to_screen((-0.3, 1.4)) == (0, 1079)
    assert m.to_screen((5, -5)) == (1919, 0)


def test_scale_is_pixels_per_unit():
    sx, sy = ZoneMapper(ZONE, SCREEN).scale()
    assert abs(sx - 1919 / 0.6) < 1e-6
    assert abs(sy - 1079 / 0.6) < 1e-6


def test_one_euro_still_input_converges():
    f = OneEuroFilter(min_cutoff=1.0, beta=0.5)
    out = None
    for i in range(10):
        out = f(i / 30, (0.4, 0.6))
    assert abs(out[0] - 0.4) < 1e-9 and abs(out[1] - 0.6) < 1e-9


def test_one_euro_reduces_jitter():
    f = OneEuroFilter(min_cutoff=1.0, beta=0.5)
    raw, filtered = [], []
    for i in range(90):
        x = 0.5 + (0.005 if i % 2 else -0.005)
        raw.append(x)
        filtered.append(f(i / 30, (x, 0.5))[0])
    assert statistics.pvariance(filtered[30:]) < 0.25 * statistics.pvariance(raw[30:])


def test_one_euro_follows_fast_move():
    f = OneEuroFilter(min_cutoff=1.0, beta=0.5)
    t = 0.0
    for _ in range(10):
        f(t, (0.2, 0.5))
        t += 1 / 30
    out = None
    for _ in range(5):
        out = f(t, (0.8, 0.5))
        t += 1 / 30
    assert out[0] > 0.7


def test_one_euro_reset_forgets_history():
    f = OneEuroFilter(min_cutoff=1.0, beta=0.5)
    f(0.0, (0.1, 0.1))
    f.reset()
    assert f(1.0, (0.9, 0.9)) == (0.9, 0.9)
