"""A pretend game that speaks the live feed over a real socket, for testing without Windows.
Chopping: walk one tile per tick, then a log every `log_ticks`; a tree falls after `per_tree` logs."""
import json
import socket
import threading

CANVAS = (765, 503)
SLOT = lambda i: [560 + (i % 4) * 42, 210 + (i // 4) * 36, 32, 32]  # noqa: E731


class FakeGame:
    def __init__(self, trees, tick_s=0.01, per_tree=2, respawn=10, log_ticks=4, junk=0, drop="Drop",
                 shift_drop="Drop", dead=(), feed_version=3, world=1, xp_each=85, covered=(), shown=None):
        self.trees = {k: dict(name=n, log=log, fallen=0, left=per_tree) for k, (n, log) in trees.items()}
        self.tick_s, self.per_tree, self.respawn, self.log_ticks = tick_s, per_tree, respawn, log_ticks
        self.drop, self.shift_drop, self.dead, self.covered = drop, shift_drop, set(dead), set(covered)
        self.shown = shown or {}    # tree -> function(part across, part down): is it visible there?
        self.feed_version, self.world, self.xp_each = feed_version, world, xp_each
        self.tick, self.pos, self.xp, self.level = 100, [50, 50], 101333, 50
        self.inv = {i: 995 for i in range(junk)}
        self.target = None
        self.timer = 0
        self.moving = False
        self.clicks, self.said = [], []
        self.lock = threading.RLock()
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.stop = threading.Event()
        threading.Thread(target=self.serve, daemon=True).start()

    def box(self, key):     # 30 px a tile, you in the middle
        return [250 + (key[0] - self.pos[0]) * 30, 160 - (key[1] - self.pos[1]) * 30, 28, 28]

    def send(self, o):
        try:
            self.conn.sendall((json.dumps(o) + "\n").encode())
        except OSError:
            self.stop.set()

    def serve(self):
        self.conn, _ = self.server.accept()
        while not self.stop.wait(self.tick_s):
            with self.lock:
                self.advance()
                self.send(self.state())
        self.conn.close()

    def advance(self):
        self.tick += 1
        self.moving = False
        for t in self.trees.values():
            if t["fallen"] and self.tick >= t["fallen"]:
                t["fallen"], t["left"] = 0, self.per_tree
        if self.target is None:
            return
        t = self.trees[self.target]
        dx, dy = self.target[0] - self.pos[0], self.target[1] - self.pos[1]
        if t["fallen"] or self.target in self.dead or len(self.inv) == 28:
            self.target = None
        elif max(abs(dx), abs(dy)) > 1:
            self.pos[0] += (dx > 0) - (dx < 0)
            self.pos[1] += (dy > 0) - (dy < 0)
            self.moving, self.timer = True, 0
        else:
            self.timer += 1
            if self.timer % self.log_ticks == 0:
                slot = next(i for i in range(28) if i not in self.inv)
                self.inv[slot] = t["log"]
                self.xp += self.xp_each
                t["left"] -= 1
                if not t["left"]:
                    t["fallen"], self.target = self.tick + self.respawn, None

    def state(self):
        trees = [dict(**{"class": "stump" if t["fallen"] else "tree"}, name=t["name"], id=1000 + k[0], x=k[0], y=k[1],
                      sx=k[0], sy=k[1], w=1, h=1, acts=[] if t["fallen"] else ["Chop down"], box=self.box(k))
                 for k, t in self.trees.items()]
        chopping = self.target is not None and not self.moving
        return dict(t="state", tick=self.tick, world=self.world, feed=self.feed_version, x=self.pos[0], y=self.pos[1],
                    p=0, anim=867 if chopping else -1, moving=self.moving, wc_xp=self.xp, wc_lvl=self.level,
                    trees=trees, inv=[[s, i, 1] for s, i in self.inv.items()], canvas_sx=0, canvas_sy=0,
                    labels=dict(canvas_w=CANVAS[0], canvas_h=CANVAS[1], inventory_slots=[
                        dict(slot=i, item=self.inv.get(i, -1), box=SLOT(i)) for i in range(28)]))

    def under(self, x, y, shift):
        inside = lambda b: b[0] <= x < b[0] + b[2] and b[1] <= y < b[1] + b[3]  # noqa: E731
        for i in range(28):
            if inside(SLOT(i)) and i in self.inv:
                return dict(option=self.shift_drop if shift else self.drop, id=self.inv[i], sx=0, sy=0), ("slot", i)
        for k, t in self.trees.items():
            b = self.box(k)
            seen = self.shown.get(k, lambda fx, fy: True)
            if inside(b) and not t["fallen"] and k not in self.covered and seen((x - b[0]) / b[2], (y - b[1]) / b[3]):
                return dict(option="Chop down", id=1000 + k[0], sx=k[0], sy=k[1]), ("tree", k)
        return dict(option="Walk here", id=0, sx=0, sy=0), ("ground", None)


class FakeHands:
    """Stands in for the Windows mouse. Sends the hover through the feed like the client does."""

    def __init__(self, game, feed):
        self.game, self.feed = game, feed

    def check(self):
        pass

    def look(self, xy, ok, shift=False):
        with self.game.lock:
            hover, _ = self.game.under(*xy, shift)
        hover.update(mx=xy[0], my=xy[1])
        return ok(hover), hover

    def click(self, xy, ok, shift=False):
        with self.game.lock:
            hover, what = self.game.under(*xy, shift)
            hover.update(t="hover", mx=xy[0], my=xy[1], menu_open=False)
            if not ok(hover):
                return False, hover
            self.game.clicks.append((self.game.tick, hover["option"], what))
            if what[0] == "slot":
                assert hover["option"] == "Drop", "clicked an item without dropping it"
                self.game.inv.pop(what[1])
                self.game.target = None
            elif what[0] == "tree":
                self.game.target, self.game.timer = what[1], 0
            return True, hover
