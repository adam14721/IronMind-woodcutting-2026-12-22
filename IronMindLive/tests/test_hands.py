"""The Windows mouse, with a pretend Windows: does it land where it should when the view is scaled?"""
import ctypes
import types
from unittest.mock import MagicMock

import pytest

pytest.importorskip("psutil")
if not hasattr(ctypes, "windll"):
    ctypes.windll = MagicMock()
from ironlive import hands  # noqa: E402


class Pretend:
    """Both the feed and Windows: the canvas starts at `at` on screen and is drawn `scale` times bigger."""

    def __init__(self, at, scale):
        self.at, self.scale, self.hover_seq, self.hover, self.clicks = at, scale, 0, None, []
        self.shift, self.shift_at_click, self.button = False, None, False

    def SetCursorPos(self, x, y):
        self.cursor = x, y
        self.hover = dict(mx=int((x - self.at[0]) / self.scale), my=int((y - self.at[1]) / self.scale), option="Drop")
        self.hover_seq += 1

    def wait_hover(self, ok, timeout):
        return bool(self.hover and ok(self.hover)), self.hover

    def mouse_event(self, what, *_):
        if what in (hands.DOWN, hands.UP):
            self.button = what == hands.DOWN
        if what == hands.DOWN:
            self.shift_at_click = self.shift
            self.clicks.append((self.hover["mx"], self.hover["my"]))

    def GetAsyncKeyState(self, key):
        return 0x8000 if {hands.VK_SHIFT: self.shift, hands.VK_LBUTTON: self.button}.get(key) else 0

    def keybd_event(self, key, scan, flags, extra):
        assert key == 0x10 and flags in (0, 2), "0 presses a key and 2 lets go; anything else is a mistake"
        self.shift = flags == 0


def make(at, scale):
    p = Pretend(at, scale)
    h = object.__new__(hands.Hands)
    h.u = h.feed = p
    h.last, h.scale, h.origin, h.finished = None, (1.0, 1.0), (0.0, 0.0), False
    h.check, h._cursor = (lambda: None), (lambda: p.cursor)
    return h, p


@pytest.mark.parametrize("scale", [1, 1.25, 1.37, 1.5, 2])
def test_lands_everywhere_on_the_canvas(scale):
    h, p = make((131, 77), scale)
    h.calibrate(types.SimpleNamespace(canvas=(765, 503), canvas_screen=(131, 77)))
    for xy in ((5, 5), (380, 250), (577, 230), (740, 480)):
        assert h.click(xy, lambda e: e["option"] == "Drop")[0]
        assert abs(p.clicks[-1][0] - xy[0]) <= 1 and abs(p.clicks[-1][1] - xy[1]) <= 1


def test_puts_itself_right_when_the_game_moved():
    h, p = make((131, 77), 1.25)
    h.calibrate(types.SimpleNamespace(canvas=(765, 503), canvas_screen=(131, 77)))
    p.at = 143, 70
    assert h.click((577, 230), lambda e: e["option"] == "Drop")[0]
    assert h.click((100, 100), lambda e: e["option"] == "Drop")[0]


def test_never_clicks_on_the_wrong_thing():
    h, p = make((0, 0), 1)
    assert h.click((50, 50), lambda e: e["option"] == "Chop down")[0] is False
    assert p.clicks == []


@pytest.mark.parametrize("option, clicks", [("Drop", True), ("Use", False)])
def test_shift_is_held_for_the_click_and_let_go_after(option, clicks):
    h, p = make((0, 0), 1)
    assert h.click((50, 50), lambda e: e["option"] == option, shift=True)[0] is clicks
    assert p.shift is False and p.shift_at_click in (True, None)
    h.look((60, 60), lambda e: e["option"] == option, shift=True)
    assert p.shift is False
    h.click((50, 50), lambda e: True)
    assert p.shift_at_click is False


def test_lets_go_of_shift_when_stopped_halfway():
    h, p = make((0, 0), 1)
    seen = []

    def check():
        seen.append(p.shift)
        if len(seen) == 2:
            raise hands.Stop("F8 pressed")

    h.check = check
    h._move_screen = lambda x, y: (h.check(), p.SetCursorPos(int(x), int(y)))
    with pytest.raises(hands.Stop):
        h.click((50, 50), lambda e: True, shift=True)
    assert seen == [True, True] and p.shift is False


def test_a_crash_while_clicking_leaves_nothing_held(monkeypatch):
    h, p = make((0, 0), 1)

    def crash(_):
        assert p.shift and p.button
        raise KeyboardInterrupt

    monkeypatch.setattr(hands.time, "sleep", crash)
    with pytest.raises(KeyboardInterrupt):
        h.click((50, 50), lambda e: True, shift=True)
    assert not p.shift and not p.button


def test_let_go_frees_everything_and_blocks_more_presses():
    h, p = make((0, 0), 1)
    p.shift = p.button = True       # as if the window was closed halfway through a click
    assert h.let_go() == [] and not p.shift and not p.button
    for shift in (True, False):
        with pytest.raises(hands.Stop):
            h.click((50, 50), lambda e: True, shift=shift)
    assert not p.shift and not p.button and not p.clicks


def test_let_go_says_what_is_still_held():
    h, p = make((0, 0), 1)
    p.shift, p.keybd_event = True, lambda *_: None
    assert h.let_go() == ["Shift"]
