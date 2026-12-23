"""Mouse input for the local client. It moves, checks what the game says a left-click would do,
and only then clicks. No random delays and nothing that tries to look human."""
import atexit
import ctypes
import ctypes.wintypes
import time

from . import safety

VK_LBUTTON, VK_SHIFT = 0x01, 0x10
F8 = 0x77
MOVE, DOWN, UP = 0x0001, 0x0002, 0x0004     # for the mouse
KEY_UP = 0x0002                             # for keys, where 0x0004 means something else
HOVER_TIMEOUT = 0.15
USER_MOVED = 25     # px
CLOSE = 3           # px: near enough to where it aimed
CORRECT = 40        # px: how far off the mouse may land and still be put right


def is_at(hover, canvas_xy):
    return abs(hover["mx"] - canvas_xy[0]) <= CLOSE and abs(hover["my"] - canvas_xy[1]) <= CLOSE


class Stop(Exception):
    """A normal reason to stop playing."""


class Hands:
    def __init__(self, hwnd, feed):
        self.u = ctypes.windll.user32
        self.hwnd, self.feed = hwnd, feed
        self.last = None
        self.scale = (1.0, 1.0)
        self.origin = (0.0, 0.0)
        self.finished = False
        self.u.GetAsyncKeyState(F8)     # forget an F8 press from before the run
        self._shift(False)              # in case something left it held down
        atexit.register(self.let_go)

    def _shift(self, down):
        if down and self.finished:
            raise Stop("this window was closed")
        self.u.keybd_event(VK_SHIFT, 0, 0 if down else KEY_UP, 0)

    def _press(self):
        if self.finished:
            raise Stop("this window was closed")
        try:
            self.u.mouse_event(DOWN, 0, 0, 0, 0)
            time.sleep(0.015)
        finally:
            self.u.mouse_event(UP, 0, 0, 0, 0)

    def let_go(self):
        """Leave the keyboard and mouse as Adam had them, however the run ended. Nothing can be pressed after this.
        Returns what Windows says is still held down, which should be nothing."""
        self.finished = True
        for _ in range(5):
            held = [name for name, key in (("Shift", VK_SHIFT), ("the left mouse button", VK_LBUTTON))
                    if self.u.GetAsyncKeyState(key) & 0x8000]
            if not held:
                break
            if "Shift" in held:
                self._shift(False)
            if "the left mouse button" in held:
                self.u.mouse_event(UP, 0, 0, 0, 0)
            time.sleep(0.02)
        return held

    def _cursor(self):
        p = ctypes.wintypes.POINT()
        self.u.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def check(self):
        """Raise Stop if Adam wants the mouse back or the game isn't the window in front."""
        if self.u.GetAsyncKeyState(F8) & 0x8001:
            raise Stop("F8 pressed")
        if self.last is not None:
            x, y = self._cursor()
            if abs(x - self.last[0]) > USER_MOVED or abs(y - self.last[1]) > USER_MOVED:
                raise Stop("you moved the mouse")
        if not safety.client_in_front(self.hwnd):
            raise Stop("the game window isn't in front")

    def _move_screen(self, x, y):
        self.check()
        self.u.SetCursorPos(int(x), int(y))
        self.u.mouse_event(MOVE, 0, 0, 0, 0)    # so the client notices the new spot
        self.last = self._cursor()

    def _screen(self, xy):
        return (self.origin[0] + self.scale[0] * xy[0], self.origin[1] + self.scale[1] * xy[1])

    def calibrate(self, world):
        """Work out where the game canvas is by moving the mouse to two places over it and
        reading back where the game saw it. Clicks nothing."""
        if world.canvas_screen is None:
            raise Stop("the feed doesn't say where the game window is; is it minimised?")
        w, h = world.canvas
        guess = world.canvas_screen
        seen = []
        for fx, fy in ((0.05, 0.08), (0.95, 0.92)):     # far apart, so it's exact everywhere between
            seq = self.feed.hover_seq
            self._move_screen(guess[0] + w * fx, guess[1] + h * fy)
            ok, hover = self.feed.wait_hover(lambda e: self.feed.hover_seq > seq and e["mx"] >= 0, 1.0)
            if not ok:
                raise Stop("the game didn't notice the mouse; is it over another window?")
            time.sleep(0.1)     # let the last hover for this spot arrive
            hover = self.feed.hover
            seen.append((self.last, (hover["mx"], hover["my"])))
        (s1, c1), (s2, c2) = seen
        if abs(c2[0] - c1[0]) < 20 or abs(c2[1] - c1[1]) < 20:
            raise Stop("couldn't match the mouse to the game view")
        self.scale = tuple((s2[i] - s1[i]) / (c2[i] - c1[i]) for i in (0, 1))
        self.origin = tuple(s1[i] - self.scale[i] * c1[i] for i in (0, 1))
        if not all(0.4 < k < 4 for k in self.scale):
            raise Stop("couldn't match the mouse to the game view")
        return self.origin, self.scale

    def _point(self, canvas_xy, ok):
        """Move to canvas_xy and wait until ok(hover) is true there. Returns (it was, last hover)."""
        def good(e):
            return is_at(e, canvas_xy) and not e.get("menu_open") and ok(e)

        seq = self.feed.hover_seq
        self._move_screen(*self._screen(canvas_xy))
        done, hover = self.feed.wait_hover(good, HOVER_TIMEOUT)
        if done or hover is None or self.feed.hover_seq == seq or is_at(hover, canvas_xy):
            return done, hover
        # The game saw the mouse a little way off: correct for that and look again.
        off = canvas_xy[0] - hover["mx"], canvas_xy[1] - hover["my"]
        if hover["mx"] < 0 or max(map(abs, off)) > CORRECT:
            return False, hover
        self.origin = tuple(self.origin[i] + self.scale[i] * off[i] for i in (0, 1))
        self._move_screen(*self._screen(canvas_xy))
        return self.feed.wait_hover(good, HOVER_TIMEOUT)

    def look(self, canvas_xy, ok, shift=False):
        """Like click, without clicking: is ok(hover) true there? Returns (it was, last hover)."""
        if shift:
            self._shift(True)
        try:
            return self._point(canvas_xy, ok)
        finally:
            if shift:
                self._shift(False)

    def click(self, canvas_xy, ok, shift=False):
        """Move to canvas_xy and click only if ok(hover) is true there. Returns (clicked, hover)."""
        if shift:
            self._shift(True)
        try:
            good, hover = self._point(canvas_xy, ok)
            if not good:
                return False, hover
            self.check()
            self._press()
            if shift:
                time.sleep(0.015)
            return True, hover
        finally:
            if shift:
                self._shift(False)
