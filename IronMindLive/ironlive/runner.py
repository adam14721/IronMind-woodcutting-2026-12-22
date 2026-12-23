"""Plays the game with a policy: one decision whenever you're free, and one record of what each
decision led to (state, choices, action, result, reward), which is what the AI will learn from."""
import json
import re

from . import world as W
from .feed import FEED_VERSION

STUCK_TICKS = 6         # standing still, not chopping, this long after a click: it didn't work
BLOCK_TICKS = 25        # how long to leave a tree that didn't work alone
DROPS_PER_TICK = 4
MISSED_CLICKS = 8       # times in a row it can't click a log before giving up
MAX_DROP_TICKS = 40


class GiveUp(Exception):
    """Something is wrong that playing on won't fix."""


# Places to try on a tree, as parts of its box. A leaning teak can miss the middle of its box, so
# this also tries the leaves (top) and the trunk (bottom) on both sides.
SPOTS = ((.5, .5), (.5, .3), (.5, .7), (.35, .4), (.65, .4), (.35, .75), (.65, .75), (.5, .15), (.5, .9))


def spots(box, canvas, first=None, parts=SPOTS):
    """(part of the box, canvas point) to try, starting with the part that worked last time."""
    x, y, w, h = box
    for part in ([first] if first else []) + [s for s in parts if s != first]:
        px, py = int(x + w * part[0]), int(y + h * part[1])
        if 0 <= px < canvas[0] and 0 <= py < canvas[1]:
            yield part, (px, py)


def plain(text):
    return re.sub(r"<[^>]*>", "", text or "")


def says_drop(hover):
    return hover["option"] == "Drop"


class Runner:
    def __init__(self, feed, hands, policy, out, kinds=tuple(W.LEVELS), dry_run=False,
                 safety_check=lambda: None):
        self.feed, self.hands, self.policy, self.out = feed, hands, policy, out
        self.kinds = kinds      # the only trees it may cut
        self.dry_run, self.safety_check = dry_run, safety_check
        self.blocked = {}       # tree key -> tick it may be tried again
        self.worked = {}        # tree key -> the part of its box that was clickable last time
        self.job = None         # the decision being carried out
        self.saw = None         # what the game showed at the last refused click
        self.drop_shift = None  # does dropping take Shift? None until it knows
        self.shown = {}         # with Shift or not -> what the game showed on a log
        self.no_drops = 0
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
            if state.get("feed") != FEED_VERSION:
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
                if (t.kind in self.kinds and t.box and W.LEVELS[t.kind] <= w.level
                        and self.blocked.get(t.key, 0) <= w.tick):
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

        for part, xy in spots(tree.box, w.canvas, self.worked.get(tree.key)):
            if self.click(xy, ok):
                self.worked[tree.key] = part
                return True
        return False

    def click(self, xy, ok, shift=False, counts=True):
        clicked, hover = self.hands.click(xy, ok, shift=shift)
        if clicked:
            self.stats["clicks"] += 1
        else:
            self.stats["refused"] += counts
            self.saw = hover
        return clicked

    def drop_some(self, w):
        """Drop a few logs. Returns how many."""
        if self.dry_run:
            return 0
        if not w.slots_visible:
            raise GiveUp("your inventory tab is closed; open it so the logs can be dropped")
        if self.drop_shift is None:
            self.find_drop_way(w)
        done = 0
        if self.drop_shift is not None:
            for _, x, y in w.log_slots[:DROPS_PER_TICK]:
                if not self.click((x, y), says_drop, shift=self.drop_shift):
                    break       # each miss costs a wait; leave time to do something else this tick
                done += 1
        if done:
            self.no_drops = 0
            return done
        self.drop_shift = None      # look again next time
        self.no_drops += 1
        if self.no_drops >= MISSED_CLICKS:
            raise GiveUp(f"the game doesn't offer Drop on your logs: it showed {self.showed()}. Turn on 'Shift click "
                         "to drop items' in the game settings, or make Drop the left-click option")
        return 0

    def find_drop_way(self, w):
        """Does a plain left-click drop logs in this client, or does it take Shift?"""
        _, x, y = w.log_slots[0]
        for shift in (False, True):
            good, hover = self.hands.look((x, y), says_drop, shift=shift)
            if hover:
                self.shown[shift] = hover["option"], hover["mx"], hover["my"]
            if good:
                self.drop_shift = shift
                return

    def showed(self):
        return (" and ".join(
            f"'{o}' at {x}, {y}{' with Shift' if s else ''}" for s, (o, x, y) in self.shown.items()) or "nothing")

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
            policy=self.policy.name, spot=[a.x, a.y], minutes=round(minutes, 2), logs=logs,
            by_tree={W.LOGS[i][0]: n for i, n in self.gained.items()},
            logs_per_hour=per_hour(logs), xp=xp, xp_per_hour=per_hour(xp),
            xp_rate=round(xp / normal, 2) if normal else None,
            normal_xp_per_hour=per_hour(normal),
            level_start=a.level, level_end=b.level,
            idle_percent=round(100 * self.stats["idle_ticks"] / max(1, self.stats["ticks"]), 1),
            decisions=self.stats["decisions"], clicks=self.stats["clicks"],
            refused_clicks=self.stats["refused"],
            dropping={None: "unknown", True: "Shift-click", False: "left-click"}[self.drop_shift],
            log_showed=self.showed() if self.shown else None)
