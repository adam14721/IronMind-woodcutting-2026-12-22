import ctypes
import types
from unittest.mock import MagicMock

import pytest

pytest.importorskip("psutil")
if not hasattr(ctypes, "windll"):
    ctypes.windll = MagicMock()
from ironlive import safety  # noqa: E402


class User32:
    """A Windows that may refuse to bring a window forward. The game is window 7."""

    def __init__(self, refuses=False, minimised=False, clicked_after=None):
        self.front, self.refuses, self.minimised, self.clicked_after = 1, refuses, minimised, clicked_after
        self.asked = 0

    def IsIconic(self, h):
        return self.minimised

    def ShowWindow(self, h, how):
        self.minimised = False

    def SetForegroundWindow(self, h):
        if not self.refuses and not self.minimised:
            self.front = h

    def GetForegroundWindow(self):
        self.asked += 1
        if self.clicked_after is not None and self.asked > self.clicked_after:
            self.front = 7
        return self.front


@pytest.mark.parametrize("windows, works, asks", [
    (User32(), True, False),
    (User32(minimised=True), True, False),
    (User32(refuses=True, clicked_after=5), True, True),
    (User32(refuses=True), False, True),
])
def test_bring_to_front(monkeypatch, windows, works, asks):
    now = [0.0]
    monkeypatch.setattr(safety, "user32", windows)
    monkeypatch.setattr(safety, "time", types.SimpleNamespace(
        monotonic=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s)))
    window = []
    monkeypatch.setattr(safety, "console", types.SimpleNamespace(
        show=lambda: window.append("shown"), hide=lambda: window.append("hidden")))
    said = []
    assert safety.bring_to_front(7, wait=10, say=said.append) is works
    assert bool(said) is asks
    assert window == (["shown", "hidden"] if asks and works else ["shown"] if asks else [])
