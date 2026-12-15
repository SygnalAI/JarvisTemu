import math

from jarvis.menu import clamp_center, hit, layout


def test_layout_first_item_on_top():
    assert layout((500, 500), 4, 100) == [(500, 400), (600, 500), (500, 600), (400, 500)]


def test_layout_six_items_equidistant():
    pts = layout((960, 540), 6, 170)
    assert len(pts) == 6
    for x, y in pts:
        assert abs(math.hypot(x - 960, y - 540) - 170) <= 1
    gaps = [math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]) for i in range(6)]
    assert max(gaps) - min(gaps) <= 2


def test_clamp_near_corner():
    assert clamp_center((10, 10), (1920, 1080), 230) == (230, 230)
    assert clamp_center((1915, 1075), (1920, 1080), 230) == (1689, 849)


def test_clamp_inside_unchanged():
    assert clamp_center((900, 500), (1920, 1080), 230) == (900, 500)


def test_hit_inside_and_outside():
    items = layout((500, 500), 4, 100)
    assert hit(items, (510, 405), 60) == 0
    assert hit(items, (590, 520), 60) == 1
    assert hit(items, (500, 500), 60) is None
    assert hit(items, (900, 900), 60) is None
