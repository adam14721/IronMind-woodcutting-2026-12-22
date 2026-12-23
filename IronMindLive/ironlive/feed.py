"""Reads the Skill Recorder live feed (127.0.0.1 only): one "state" line per game tick, a "hover"
line whenever the option under the mouse changes, "msg" lines for game messages and "hitsplat"
lines when something hits you."""
import json
import socket
import threading
import time
from collections import deque

PORT = 43620
FEED_VERSION = 3


class FeedLost(Exception):
    pass


class Feed(threading.Thread):
    def __init__(self, port=PORT):
        super().__init__(daemon=True)
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=2)
        self.sock.settimeout(None)
        self.changed = threading.Condition()
        self.state = None
        self.hover = None
        self.hover_seq = 0
        self.messages = deque(maxlen=50)
        self.was_hit = False
        self.hits = deque(maxlen=200)   # ticks an NPC hit you on
        self.closed = False

    def run(self):
        buf = b""
        while True:
            try:
                chunk = self.sock.recv(65536)
            except OSError:
                chunk = b""
            if not chunk:
                with self.changed:
                    self.closed = True
                    self.changed.notify_all()
                return
            buf += chunk
            *lines, buf = buf.split(b"\n")
            for line in lines:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                with self.changed:
                    if e.get("t") == "state":
                        self.state = e
                        if self.was_hit:    # hits arrive just before the state of their tick
                            self.hits.append(e["tick"])
                            self.was_hit = False
                    elif e.get("t") == "hitsplat":
                        self.was_hit = True
                    elif e.get("t") == "hover":
                        self.hover = e
                        self.hover_seq += 1
                    elif e.get("t") == "msg":
                        self.messages.append(e)
                    self.changed.notify_all()

    def close(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()

    def next_state(self, after_tick, timeout=3.0):
        """The newest state with a tick other than after_tick."""
        end = time.monotonic() + timeout
        with self.changed:
            while True:
                if self.closed:
                    raise FeedLost("the game client closed the live feed")
                if self.state is not None and self.state["tick"] != after_tick:
                    return self.state
                left = end - time.monotonic()
                if left <= 0:
                    raise FeedLost(f"no game ticks from the live feed for {timeout:.0f} seconds")
                self.changed.wait(left)

    def wait_hover(self, ok, timeout):
        """Wait until ok(hover) is true. Returns (True/False, last hover)."""
        end = time.monotonic() + timeout
        with self.changed:
            while True:
                if self.hover is not None and ok(self.hover):
                    return True, self.hover
                left = end - time.monotonic()
                if left <= 0 or self.closed:
                    return False, self.hover
                self.changed.wait(left)

    def take_messages(self):
        with self.changed:
            out = [m.get("msg", "") for m in self.messages]
            self.messages.clear()
        return out
