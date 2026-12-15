import random

import pytest

from handgen import end, feed, gone, hand, stream
from jarvis.commands import MouseDown, MouseUp, MoveCursor, Scroll
from jarvis.config import Config
from jarvis.engine import Engine
from jarvis.poses import Pose

SCREEN = (1920, 1080)


@pytest.fixture
def eng():
    return Engine(Config(), SCREEN)


def moves(cmds):
    return [c for c in cmds if isinstance(c, MoveCursor)]


def test_handgen_poses_classify():
    from jarvis.poses import classify

    cfg = Config().poses
    for name, pose in [("point", Pose.POINT), ("pinch", Pose.PINCH), ("two", Pose.TWO),
                       ("palm", Pose.PALM), ("fist", Pose.FIST), ("relaxed", Pose.OTHER)]:
        assert classify(hand(name), cfg) == pose, name


def test_point_moves_cursor(eng):
    cmds = feed(eng, stream("point", 0.0, 10 / 30))
    last = moves(cmds)[-1]
    ex, ey = eng.mapper.to_screen((0.5, 0.45))
    assert abs(last.x - ex) <= 3 and abs(last.y - ey) <= 3
    assert eng.state.cursor == (last.x, last.y)
    assert eng.state.pose == Pose.POINT


def test_jitter_does_not_spam_moves(eng):
    rnd = random.Random(1)
    frames = [(i / 30, hand("point", (0.5 + rnd.uniform(-0.001, 0.001), 0.45 + rnd.uniform(-0.001, 0.001))))
              for i in range(60)]
    feed(eng, frames[:15])
    assert len(moves(feed(eng, frames[15:]))) <= 3


def test_pinch_click(eng):
    a = stream("point", 0.0, 5 / 30)
    b = stream("pinch", end(a), 5 / 30)
    c = stream("point", end(b), 5 / 30)
    buttons = [c for c in feed(eng, a + b + c) if isinstance(c, (MouseDown, MouseUp))]
    assert buttons == [MouseDown(), MouseUp()]


def test_cursor_frozen_at_click(eng):
    a = stream("point", 0.0, 10 / 30)
    feed(eng, a)
    b = stream("pinch", end(a), 0.4, to=(0.51, 0.45))
    t_down, after = None, []
    for t, lm in b:
        for c in eng.update(t, lm):
            if isinstance(c, MouseDown):
                t_down = t
            elif isinstance(c, MoveCursor) and t_down is not None and t - t_down < 0.15:
                after.append(c)
    assert t_down is not None
    assert after == []


def test_drag_moves_cursor(eng):
    a = stream("point", 0.0, 10 / 30)
    b = stream("pinch", end(a), 0.3)
    c = stream("pinch", end(b), 0.7, to=(0.6, 0.45))
    d = stream("pinch", end(c), 0.2, at=(0.6, 0.45))
    feed(eng, a + b)
    x0 = eng.state.cursor[0]
    cmds = feed(eng, c + d)
    assert MouseUp() not in cmds
    dx = moves(cmds)[-1].x - x0
    expected = 0.1 * eng.mapper.scale()[0]
    assert abs(dx - expected) <= 0.1 * expected


def test_hand_lost_mid_drag_releases(eng):
    a = stream("pinch", 0.0, 10 / 30)
    assert MouseDown() in feed(eng, a)
    assert eng.update(end(a), None) == [MouseUp()]
    assert eng.state.pinching is False


def test_pause_mid_drag_releases(eng):
    a = stream("pinch", 0.0, 10 / 30)
    feed(eng, a)
    assert eng.set_paused(True) == [MouseUp()]
    assert feed(eng, stream("point", end(a), 0.5, to=(0.7, 0.6))) == []
    assert eng.state.paused is True
    assert eng.set_paused(False) == []


def test_scroll_up_and_down(eng):
    a = stream("two", 0.0, 5 / 30, at=(0.5, 0.5))
    b = stream("two", end(a), 0.5, at=(0.5, 0.5), to=(0.5, 0.37))
    c = stream("two", end(b), 0.5, at=(0.5, 0.37), to=(0.5, 0.5))
    feed(eng, a)
    up = feed(eng, b)
    down = feed(eng, c)
    assert all(isinstance(x, Scroll) for x in up + down)
    assert sum(x.clicks for x in up) == 3
    assert sum(x.clicks for x in down) == -3


def test_single_frame_glitch_ignored(eng):
    a = stream("point", 0.0, 10 / 30)
    frames = a[:5] + [(a[5][0], hand("pinch"))] + a[6:]
    assert MouseDown() not in feed(eng, frames)


def test_no_hand_no_commands(eng):
    assert feed(eng, gone(0.0, 1.0)) == []
    assert eng.state.pose is None and eng.state.cursor is None


@pytest.mark.parametrize("edge", ["top", "bottom"])
def test_screen_edges_reachable_with_wrist_in_frame(eng, edge):
    """Рука ~0.2 кадра (сидишь в полуметре): до верха и низа экрана достаём, не выводя запястье из кадра."""
    probe = hand("point", (0.5, 0.0), size=0.2)
    wrist_below_tip = probe[0][1] - probe[8][1]
    tip_y = 0.95 - wrist_below_tip if edge == "bottom" else 0.08
    assert tip_y + wrist_below_tip <= 0.95
    cmds = feed(eng, stream("point", 0.0, 0.6, at=(0.5, tip_y), size=0.2))
    assert moves(cmds)[-1].y == (1079 if edge == "bottom" else 0)
