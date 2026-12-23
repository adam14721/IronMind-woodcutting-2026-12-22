"""Local-server-only guard, taken from the 2-tick teak agent.

The agent must only ever play on Adam's local RSMod server through RSProx. Before it starts,
and every few seconds while it runs, these checks must all pass or it stops:

  1. Something is listening on port 43594 on this PC (the RSMod server).
  2. There is an open connection to 127.0.0.1:43594 (the client, through RSProx, on RSMod).
  3. Nothing on this PC is connected to port 43594/43595 on any address outside this PC.
     The live game's worlds use those ports, so if any client here is logged in to the live
     game, the agent refuses to run at all, whichever window it is in.
  4. The window it clicks belongs to the RuneLite client that RSProx launched (it runs on
     RSProx's own Java), and that window is in front at the moment of every click.

There is deliberately nothing here, or anywhere in the agent, that tries to look human or
avoid bot detection: no random delays, no curved mouse paths, no jitter.
"""
import ctypes
import ctypes.wintypes as wt
import ipaddress
import time

import psutil

from . import console

GAME_PORTS = {43594, 43595}
LOCAL_PORT = 43594
FEED_PORT = 43620
SW_RESTORE = 9

user32 = ctypes.windll.user32


class NotLocal(Exception):
    pass


def _is_loopback(ip):
    try:
        return ipaddress.ip_address(ip.split("%")[0]).is_loopback
    except ValueError:
        return False


def check_network():
    """Raise NotLocal unless the only game connection on this PC is to the local server."""
    conns = psutil.net_connections(kind="tcp")
    listening = any(c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port == LOCAL_PORT for c in conns)
    if not listening:
        raise NotLocal("Nothing is listening on port 43594, so the local RSMod server isn't running.")
    remote_game = [c for c in conns if c.status == psutil.CONN_ESTABLISHED and c.raddr
                   and c.raddr.port in GAME_PORTS and not _is_loopback(c.raddr.ip)]
    if remote_game:
        r = remote_game[0].raddr
        raise NotLocal(f"Something on this PC is connected to a game server at {r.ip}:{r.port}, "
                       "which is not the local server. The agent never runs while the live game is connected.")
    local_game = [c for c in conns if c.status == psutil.CONN_ESTABLISHED and c.raddr
                  and c.raddr.port == LOCAL_PORT and _is_loopback(c.raddr.ip)]
    if not local_game:
        raise NotLocal("No client is logged in to the local server (no connection to 127.0.0.1:43594).")


def is_rsprox_client(pid):
    """True for the RuneLite that RSProx launched: it runs on RSProx's own Java
    (%LOCALAPPDATA%\\RSProx\\jdk), unlike the normal RuneLite.exe used for the live game."""
    try:
        exe = psutil.Process(pid).exe().lower().replace("/", "\\")
    except psutil.Error:
        return False
    return "\\rsprox\\jdk\\" in exe


def window_pid(hwnd):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def feed_pid():
    """The program sending the Skill Recorder's live feed, which is the game client itself."""
    return next((c.pid for c in psutil.net_connections(kind="tcp")
                 if c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port == FEED_PORT), None)


def find_client_window():
    """The visible RuneLite window that RSProx launched, or raise NotLocal. RSProx has a window of
    its own on the same Java, so the one sending the live feed wins over the biggest one."""
    found = []
    client = feed_pid()

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = window_pid(hwnd)
        if is_rsprox_client(pid):
            r = wt.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(r))
            found.append((pid == client, (r.right - r.left) * (r.bottom - r.top), hwnd))
        return True

    user32.EnumWindows(cb, 0)
    if not found:
        raise NotLocal("Couldn't find a RuneLite window launched by RSProx. Start it with the "
                       "'RSProx with Skill Recorder' shortcut and log in to the local server.")
    return max(found)[-1]


def client_in_front(hwnd):
    return user32.GetForegroundWindow() == hwnd


def bring_to_front(hwnd, wait=60, say=print):
    """Put the game in front. Windows doesn't always let a program do that, so if it refuses, ask
    for a click on the game and wait for it. Returns whether the game ended up in front."""
    if user32.IsIconic(hwnd):       # minimised
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.5)
    if client_in_front(hwnd):
        return True
    console.show()
    say(f"\nWindows didn't let me bring the game to the front. Click on the game window now ({wait} seconds)...")
    end = time.monotonic() + wait
    while time.monotonic() < end:
        time.sleep(0.1)
        if client_in_front(hwnd):
            say("Thanks. Now take your hand off the mouse.")
            console.hide()
            time.sleep(2)
            return client_in_front(hwnd)
    return False


def full_check(hwnd=None):
    check_network()
    if hwnd is not None and not is_rsprox_client(window_pid(hwnd)):
        raise NotLocal("The game window no longer belongs to the RSProx client.")
