"""The practice game speaking the live feed over a real socket, so the whole AI can be tested:
feed, decisions, clicks, records and score. Two teaks beside you, one more a few tiles away."""
import json
import socket
import threading

from ironlive.practice import Practice, Rules

CANVAS = (765, 503)
TREES = [(49, 50), (51, 50)]
FAR = (54, 50)
BOXES = [[180, 120, 60, 60], [300, 120, 60, 60]]
FAR_BOX = [420, 120, 60, 60]
TILE = [245, 150, 50, 40]
SLOT = lambda i: [560 + (i % 4) * 42, 210 + (i // 4) * 36, 32, 32]  # noqa: E731
JUNK = Rules().junk


class FakeTickGame:
    def __init__(self, rules=None, tick_s=0.012, walk_needs_shift=False, hp_loss=0, weapon=861, style=1,
                 retaliate=True, bird_on_tile=False, seed=1, drop="shift", logs=0):
        self.game = Practice(rules or Rules(), seed)
        self.tick_s, self.walk_needs_shift, self.hp_loss = tick_s, walk_needs_shift, hp_loss
        self.weapon, self.style, self.retaliate, self.bird_on_tile = weapon, style, retaliate, bird_on_tile
        self.tick, self.hp, self.x = 1000, 80, 50
        self.drop = drop        # "shift", "left" or "never"
        self.game.logs = logs
        self.slots = {JUNK + i: 6333 for i in range(logs)}      # slot -> log
        self.queue, self.clicks = [], []
        self.lock = threading.RLock()
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.stop = threading.Event()
        threading.Thread(target=self.serve, daemon=True).start()

    def send(self, o):
        try:
            self.conn.sendall((json.dumps(o) + "\n").encode())
        except OSError:
            self.stop.set()

    def serve(self):
        self.conn, _ = self.server.accept()
        self.conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)     # as the recorder does
        while not self.stop.wait(self.tick_s):
            with self.lock:
                *early, last = self.queue or [("wait", None)]
                self.queue = []
                for a in early:
                    self.game._input(*a)
                got = self.game.step(last)
                if got:
                    self.slots[next(i for i in range(JUNK, 28) if i not in self.slots)] = 6333
                self.tick += 1
                if self.game.hit:
                    self.hp -= self.hp_loss
                    self.send(dict(t="hitsplat", tick=self.tick - 1, amount=self.hp_loss))
                self.send(self.state())
        self.conn.close()

    def state(self):
        def tree(key, box, up):
            return {"class": "tree" if up else "stump", "name": "Teak Tree", "id": 9036, "x": key[0], "y": key[1],
                    "sx": key[0], "sy": key[1], "w": 1, "h": 1, "acts": ["Chop down"] if up else [], "box": box}
        g = self.game
        return dict(
            t="state", tick=self.tick, world=1, feed=3, x=self.x, y=50, p=0, anim=-1, moving=False,
            wc_xp=300000 + 85 * g.total, wc_lvl=61, hp=self.hp, hp_max=80, weapon=self.weapon, style=self.style,
            retaliate=self.retaliate, canvas_sx=0, canvas_sy=0,
            trees=[tree(FAR, FAR_BOX, True)] + [tree(k, b, g.standing(i)) for i, (k, b) in enumerate(zip(TREES, BOXES))],
            inv=[[i, 1351, 1] for i in range(JUNK)] + [[i, 6333, 1] for i in sorted(self.slots)],
            labels=dict(canvas_w=CANVAS[0], canvas_h=CANVAS[1], my_tile=TILE, inventory_slots=[
                dict(slot=i, item=1351 if i < JUNK else self.slots.get(i, -1), box=SLOT(i)) for i in range(28)]))

    def under(self, x, y, shift):
        inside = lambda b: b[0] <= x < b[0] + b[2] and b[1] <= y < b[1] + b[3]  # noqa: E731
        for i in self.slots:
            if inside(SLOT(i)):
                drops = self.drop == ("shift" if shift else "left")     # with Shift, Adam's client shows "Use"
                return dict(option="Drop" if drops else "Use", id=6333, sx=0, sy=0), ("slot", i)
        for i, b in enumerate(BOXES):
            if inside(b) and self.game.standing(i):
                return dict(option="Chop down", id=9036, sx=TREES[i][0], sy=TREES[i][1]), ("tree", i)
        if inside(FAR_BOX):
            return dict(option="Chop down", id=9036, sx=FAR[0], sy=FAR[1]), ("far tree", 0)
        if self.bird_on_tile and inside([260, 160, 20, 20]):
            return dict(option="Attack", id=1, sx=0, sy=0), ("bird", 0)
        if self.walk_needs_shift and not shift:
            return dict(option="Take", id=6333, sx=0, sy=0), ("ground log", 0)
        return dict(option="Walk here", id=0, sx=0, sy=0), ("ground", None)


class FakeTickHands:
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
            hover, (what, i) = self.game.under(*xy, shift)
            hover.update(mx=xy[0], my=xy[1])
            if not ok(hover):
                return False, hover
            assert what in ("tree", "ground", "slot"), f"clicked {what}"
            self.game.clicks.append((self.game.tick, what, i))
            if what == "slot":
                assert hover["option"] == "Drop", "clicked an item without dropping it"
                self.game.slots.pop(i)
                self.game.queue.append(("drop", 1))
            else:
                self.game.queue.append(("chop", i) if what == "tree" else ("ground", None))
            return True, hover
