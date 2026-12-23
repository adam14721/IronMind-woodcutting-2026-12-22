"""This program's own window: minimised while it plays so it doesn't cover the game, back at the end."""
import ctypes
import time
from contextlib import contextmanager

MINIMISE, RESTORE = 6, 9
CLOSED = 2      # what Windows says when someone closes the window
_handlers = []  # Windows only keeps the address, so Python has to keep these alive


def _show(how):
    window = ctypes.windll.kernel32.GetConsoleWindow()
    if window:
        ctypes.windll.user32.ShowWindow(window, how)
        time.sleep(0.3)


def show():
    _show(RESTORE)


def hide():
    _show(MINIMISE)


def when_closed(do):
    """Closing the window ends Python without any clean-up, so do this first."""
    def handler(event):
        if event == CLOSED:
            do()
        return False    # then carry on as usual

    _handlers.append(ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)(handler))
    ctypes.windll.kernel32.SetConsoleCtrlHandler(_handlers[-1], True)


@contextmanager
def out_of_the_way():
    hide()
    try:
        yield
    finally:
        show()
