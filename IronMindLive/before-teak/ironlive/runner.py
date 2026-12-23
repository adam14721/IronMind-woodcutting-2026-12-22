"""Plays the game with a policy: one decision whenever you're free, and one record of what each
decision led to (state, choices, action, result, reward), which is what the AI will learn from."""
import json
import re

from . import world as W

STUCK_TICKS = 6         # standing still, not chopping, this long after a click: it didn't work
BLOCK_TICKS = 25        # how long to leave a tree that didn't work alone
DROPS_PER_TICK = 4
MISSED_CLICKS = 8       # refused clicks in a row before giving up
MAX_DROP_TICKS = 40


class GiveUp(Exception):
    """Something is wrong that playing on won't fix."""


def spots(box, canvas):
    """Places to try clicking on a tree: the middle first, then around it."""
    x, y, w, h = box
    for fx, fy in ((.5, .5), (.5, .65), (.5, .35), (.35, .5), (.65, .5), (.5, .8)):
        px, py = int(x + w * fx), int(y + h * fy)
        if 0 <= px < canvas[0] and 0 <= py < canvas[1]:
            yield px, py


def plain(text):
    return re.sub(r"<[^>]*>", "", text or "")


class Runner:
    def __init__(self, feed, hands, policy, out, dry_run=False, safety_check=lambda: None):
        self.feed, self.hands, self.policy, self.out = feed, hands, policy, out
        self.dry_run, self.safety_check = dry_run, safety_check
        self.blocked = {}       # tree key -> tick it may be tried again
        self.job = None         # the decision being carried out
        self.missed = 0
        self.saw = None         # what the game showed at the last refused click
        self.use_shift = False
        self.stats = dict(clicks=0, refused=0, decisions=0, idle_ticks=0, ticks=0)
        self.first = self.last = None
        self.gained = {}        # log id -> logs chopped
        self.xp_seen = self.logs_seen = 0

    # ---------------------------------------------------------------- the loop

    def run(self, ticks):
        """Play for this many game ticks (0.6 s each)."""
        tick = None
        start = None
        while True:
            state = self.feed.next_state(tick)
            tick = state["tick"]
            if state.get("world") != 1:
                raise GiveUp(f"the client is on world {state.get('world')}; the local server is world 1")
            if state.get("feed") != 2:
                raise GiveUp("the client has the old Skill Recorder; start it with 'Start RSProx.cmd'")
            w = W.parse(state)
            if start is None:
                start = tick
                self.first = w
            self.track(w)
            if tick - start >= ticks:
                self.finish(w, "end of run")
                return
            self.safety_check()
            self.hands.check()
            self.step(w)

    def track(self, w):
        if self.last is not None:
            self.stats["ticks"] += w.tick - self.last.tick
            for item in set(w.logs) | set(self.last.logs):
                more = w.logs.get(item, 0) - self.last.logs.get(item, 0)
                if more > 0:
                    self.gained[item] = self.gained.get(item, 0) + more
            if w.anim == -1 and not w.moving:
                self.stats["idle_ticks"] += w.tick - self.last.tick
        self.last = w

    def step(self, w):
        said = [plain(m) for m in self.feed.take_messages()]
        if self.job is not None:
            result = self.progress(w, said)
            if result is None:
                return
            self.finish(w, result)
        if w.full and not w.log_count:
            raise GiveUp("your inventory is full of things that aren't logs")
        choices = self.choices(w)
        action = self.policy.choose(w, choices)
        if action not in choices:
            raise GiveUp(f"the policy chose {action}, which isn't possible now")
        self.start(w, action, choices)

    def choices(self, w):
        out = []
        if not w.full:
            for t in w.trees:
                if t.box and W.LEVELS[t.kind] <= w.level and self.blocked.get(t.key, 0) <= w.tick:
                    out.append(("chop", t.key))
        if w.log_count:
            out.append(("drop", None))
        out.append(("wait", None))
        return out

    # ---------------------------------------------------------------- doing things

    def start(self, w, action, choices):
        self.stats["decisions"] += 1
        self.job = dict(action=action, choices=choices, world=w, busy_tick=w.tick,
                        xp=w.xp, clicked=False)
        if action[0] == "chop":
            if self.click_tree(w, w.tree(action[1])):
                self.job["clicked"] = True
            else:
                self.block(w, action[1])
                self.finish(w, "couldn't click it")
        elif action[0] == "drop":
            self.drop_some(w)

    def progress(self, w, said):
        """None while the current job is still going, else how it ended."""
        kind, key = self.job["action"]
        since = w.tick - self.job["world"].tick
        if kind == "wait":
            return "waited"
        if kind == "drop":
            if not w.log_count:
                return "dropped"
            if since > MAX_DROP_TICKS:
                raise GiveUp("the logs aren't dropping")
            self.drop_some(w)
            return None
        if any("need a Woodcutting level" in m or "can't reach" in m for m in said):
            self.block(w, key)
            return "refused by the game"
        if any("need an axe" in m or "do not have an axe" in m for m in said):
            raise GiveUp("the game says you need an axe")
        if w.full:
            return "inventory full"
        if w.tree(key) is None:
            return "tree gone"
        if w.anim != -1 or w.moving or w.xp > self.last_xp():
            self.job["busy_tick"] = w.tick
        self.job["seen_xp"] = w.xp
        if w.tick - self.job["busy_tick"] >= STUCK_TICKS:
            if w.xp == self.job["xp"]:
                self.block(w, key)
                return "nothing happened"
            return "stopped chopping"
        return None

    def last_xp(self):
        return self.job.get("seen_xp", self.job["xp"])

    def block(self, w, key):
        self.blocked[key] = w.tick + BLOCK_TICKS

    def click_tree(self, w, tree):
        if self.dry_run:
            return True

        def ok(h):
            return (h["option"].lower().startswith("chop") and h["id"] == tree.id
                    and (h["sx"], h["sy"]) == tree.key)

        for xy in spots(tree.box, w.canvas):
            if self.click(xy, ok):
                return True
        return False

    def click(self, xy, ok, shift=False, counts=True):
        clicked, hover = self.hands.click(xy, ok, shift=shift)
        if clicked:
            self.stats["clicks"] += 1
            self.missed = 0
        elif counts:
            self.stats["refused"] += 1
            self.saw = hover
        return clicked

    def drop_some(self, w):
        if self.dry_run:
            return
        if not w.slots_visible:
            raise GiveUp("your inventory tab is closed; open it so the logs can be dropped")

        def ok(h):
            return h["option"] == "Drop"

        done = 0
        for slot, x, y in w.log_slots[:DROPS_PER_TICK]:
            if self.click((x, y), ok, shift=self.use_shift, counts=False):
                done += 1
                continue
            # Left-click may be "Use": try the other way (Shift held or not) and remember it.
            if self.click((x, y), ok, shift=not self.use_shift):
                self.use_shift = not self.use_shift
                done += 1
        if done:
            return
        self.missed += 1
        if self.missed >= MISSED_CLICKS:
            raise GiveUp("the game doesn't offer Drop on your logs; turn on 'Shift click to drop items' in the game settings")

    # ---------------------------------------------------------------- records

    def finish(self, w, result):
        job, self.job = self.job, None
        if job is None:
            return
        before = job["world"]
        extra = dict(saw=self.saw) if result == "couldn't click it" else {}
        self.write(dict(
            t="decision", tick=before.tick, state=self.summary(before),
            choices=[self.describe(before, c) for c in job["choices"]],
            action=self.describe(before, job["action"]), result=result, ticks=w.tick - before.tick,
            xp=w.xp - before.xp, next=self.summary(w), **extra))

    def describe(self, w, action):
        kind, key = action
        if kind != "chop":
            return dict(do=kind)
        t = w.tree(key)
        return dict(do="chop", tree=t.kind, at=list(key), dist=t.dist)

    def summary(self, w):
        return dict(x=w.x, y=w.y, level=w.level, xp=w.xp, logs=w.log_count, free=w.free)

    def write(self, row):
        self.out.write(json.dumps(row) + "\n")
        self.out.flush()

    def score(self):
        a, b = self.first, self.last
        minutes = self.stats["ticks"] * 0.6 / 60
        logs = sum(self.gained.values())
        xp = b.xp - a.xp
        normal = sum(W.LOGS[i][2] * n for i, n in self.gained.items())
        per_hour = (lambda v: round(v * 60 / minutes)) if minutes else (lambda v: 0)
        return dict(
            policy=self.policy.name, minutes=round(minutes, 2), logs=logs,
            by_tree={W.LOGS[i][0]: n for i, n in self.gained.items()},
            logs_per_hour=per_hour(logs), xp=xp, xp_per_hour=per_hour(xp),
            xp_rate=round(xp / normal, 2) if normal else None,
            normal_xp_per_hour=per_hour(normal),
            level_start=a.level, level_end=b.level,
            idle_percent=round(100 * self.stats["idle_ticks"] / max(1, self.stats["ticks"]), 1),
            decisions=self.stats["decisions"], clicks=self.stats["clicks"],
            refused_clicks=self.stats["refused"])
