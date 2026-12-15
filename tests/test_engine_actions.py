import pytest

from handgen import end, feed, gone, hand, stream
from jarvis.commands import Launch, MouseDown, WindowAction
from jarvis.config import Config
from jarvis.engine import Engine

SCREEN = (1920, 1080)
CENTER = (0.5, 0.45)


@pytest.fixture
def eng():
    return Engine(Config(), SCREEN)


def actions(cmds):
    return [c for c in cmds if isinstance(c, WindowAction)]


def uneven(pose, t0, duration, at, to=None):
    """15 fps с неровными промежутками 0.05/0.08 с."""
    to = to or at
    ts, t, i = [], t0, 0
    while t < t0 + duration:
        ts.append(t)
        t += 0.05 if i % 2 == 0 else 0.08
        i += 1
    n = len(ts)
    return [
        (tt, hand(pose, (at[0] + (to[0] - at[0]) * k / (n - 1), at[1] + (to[1] - at[1]) * k / (n - 1))))
        for k, tt in enumerate(ts)
    ]


def screen_to_norm(eng, p):
    sx, sy = eng.mapper.scale()
    z = eng.cfg.zone
    return p[0] / sx + z.x0, p[1] / sy + z.y0


def open_menu(eng, t0=0.0):
    a = stream("palm", t0, 1.2, at=CENTER)
    feed(eng, a)
    assert eng.state.menu is not None
    return end(a)


SWIPES = [
    ((0.5, 0.3), (0.5, 0.6), "minimize"),
    ((0.5, 0.6), (0.5, 0.3), "maximize"),
    ((0.65, 0.45), (0.35, 0.45), "prev"),
    ((0.35, 0.45), (0.65, 0.45), "next"),
]


@pytest.mark.parametrize("start,stop,kind", SWIPES)
def test_swipe_each_direction(eng, start, stop, kind):
    a = stream("palm", 0.0, 0.2, at=start)
    b = stream("palm", end(a), 0.25, at=start, to=stop)
    c = stream("palm", end(b), 0.2, at=stop)
    assert actions(feed(eng, a + b + c)) == [WindowAction(kind)]


def test_slow_move_is_not_swipe(eng):
    assert actions(feed(eng, stream("palm", 0.0, 2.0, at=(0.5, 0.3), to=(0.5, 0.6)))) == []


def test_diagonal_is_not_swipe(eng):
    assert actions(feed(eng, stream("palm", 0.0, 0.25, at=(0.35, 0.3), to=(0.6, 0.55)))) == []


@pytest.mark.parametrize("gap,count", [(0.05, 1), (1.0, 2)])
def test_swipe_cooldown(eng, gap, count):
    a = stream("palm", 0.0, 0.25, at=(0.5, 0.3), to=(0.5, 0.6))
    g = gone(end(a), gap)
    b = stream("palm", end(g), 0.25, at=(0.5, 0.3), to=(0.5, 0.6))
    assert len(actions(feed(eng, a + g + b))) == count


def test_swipe_at_15fps(eng):
    frames = uneven("palm", 0.0, 0.3, at=(0.5, 0.3), to=(0.5, 0.62))
    assert actions(feed(eng, frames)) == [WindowAction("minimize")]


def test_hold_opens_menu(eng):
    frames = stream("palm", 0.0, 1.2, at=CENTER)
    for t, lm in frames:
        eng.update(t, lm)
        if abs(t - 0.2) < 0.017:
            assert eng.state.menu_progress is None
        if abs(t - 0.5) < 0.017:
            assert eng.state.menu_progress == pytest.approx(0.5, abs=0.1)
    m = eng.state.menu
    assert m is not None
    from jarvis.menu import clamp_center

    cfg = eng.cfg.menu
    ex, ey = clamp_center(eng.mapper.to_screen(hand("palm", CENTER)[8][:2]), SCREEN, cfg.radius + cfg.item_radius)
    assert abs(m.center[0] - ex) <= 1 and abs(m.center[1] - ey) <= 1
    assert len(m.items) == 6 and m.labels[0] == "Браузер"
    assert eng.state.menu_progress is None


def test_hold_at_15fps_opens_menu(eng):
    feed(eng, uneven("palm", 0.0, 1.3, at=CENTER))
    assert eng.state.menu is not None


def test_menu_select_launches(eng):
    t = open_menu(eng)
    target = screen_to_norm(eng, eng.state.menu.items[2])
    a = stream("point", t, 0.5, at=target)
    feed(eng, a)
    assert eng.state.menu.hover == 2
    cmds = feed(eng, stream("pinch", end(a), 5 / 30, at=target))
    assert [c for c in cmds if isinstance(c, (Launch, MouseDown))] == [Launch(2)]
    assert eng.state.menu is None


def test_menu_pinch_on_empty_closes(eng):
    t = open_menu(eng)
    middle = screen_to_norm(eng, eng.state.menu.center)
    a = stream("point", t, 0.5, at=middle)
    feed(eng, a)
    assert eng.state.menu.hover is None
    assert feed(eng, stream("pinch", end(a), 0.5, at=middle)) == []
    assert eng.state.menu is None


def test_menu_timeout(eng):
    t = open_menu(eng)
    feed(eng, stream("point", t, 7.0, at=CENTER))
    assert eng.state.menu is not None
    feed(eng, stream("point", t + 7.0, 1.5, at=CENTER))
    assert eng.state.menu is None


def test_menu_lost_hand_closes(eng):
    t = open_menu(eng)
    feed(eng, gone(t, 1.5))
    assert eng.state.menu is not None
    feed(eng, gone(t + 1.5, 1.0))
    assert eng.state.menu is None


def test_grab_closes_window(eng):
    a = stream("palm", 0.0, 0.4, at=CENTER)
    b = stream("fist", end(a), 0.4, at=CENTER)
    assert feed(eng, a + b) == [WindowAction("close")]


def test_grab_closes_menu_not_window(eng):
    t = open_menu(eng)
    assert actions(feed(eng, stream("fist", t, 0.4, at=CENTER))) == []
    assert eng.state.menu is None


def test_fist_alone_does_nothing(eng):
    a = stream("relaxed", 0.0, 0.5, at=CENTER)
    b = stream("fist", end(a), 1.0, at=CENTER)
    assert feed(eng, a + b) == []


def test_slow_fist_after_palm_does_nothing(eng):
    a = stream("palm", 0.0, 0.4, at=CENTER)
    b = stream("relaxed", end(a), 0.8, at=CENTER)
    c = stream("fist", end(b), 0.5, at=CENTER)
    assert feed(eng, a + b + c) == []


def test_swipe_then_fist_does_not_close(eng):
    a = stream("palm", 0.0, 0.25, at=(0.5, 0.3), to=(0.5, 0.6))
    b = stream("fist", end(a), 0.4, at=(0.5, 0.6))
    assert actions(feed(eng, a + b)) == [WindowAction("minimize")]


def test_paused_ignores_everything(eng):
    eng.set_paused(True)
    a = stream("palm", 0.0, 0.25, at=(0.5, 0.3), to=(0.5, 0.6))
    b = stream("palm", end(a), 1.5, at=CENTER)
    c = stream("fist", end(b), 0.4, at=CENTER)
    assert feed(eng, a + b + c) == []
    assert eng.state.menu is None


def test_grab_works_after_earlier_swipe(eng):
    a = stream("palm", 0.0, 0.25, at=(0.5, 0.3), to=(0.5, 0.6))
    b = stream("palm", end(a), 0.7, at=(0.5, 0.6))
    c = stream("fist", end(b), 0.4, at=(0.5, 0.6))
    assert actions(feed(eng, a + b + c)) == [WindowAction("minimize"), WindowAction("close")]


def test_state_hand_follows_index_tip(eng):
    feed(eng, stream("palm", 0.0, 0.3, at=(0.35, 0.3)))
    hx, hy = eng.state.hand
    ex, ey = eng.mapper.to_screen(hand("palm", (0.35, 0.3))[8][:2])
    assert abs(hx - ex) <= 2 and abs(hy - ey) <= 2
    eng.update(1.0, None)
    assert eng.state.hand is None


def test_menu_opens_where_pointing_finger_will_be(eng):
    """Открыл меню ладонью, сложил пальцы в ☝ на том же месте — курсор в центре меню."""
    palm_at = (0.5, 0.6)
    a = stream("palm", 0.0, 1.2, at=palm_at)
    feed(eng, a)
    tip = hand("palm", palm_at)[8][:2]
    feed(eng, stream("point", end(a), 0.5, at=tip))
    cx, cy = eng.state.menu.center
    x, y = eng.state.cursor
    assert abs(x - cx) <= 40 and abs(y - cy) <= 40
