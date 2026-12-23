"""Plays with the learning AI: one look, one action every game tick, standing on one tile."""
import time

from .learner import DROP, GROUND, NAMES, NOTHING, OTHER, SAME, Eyes
from .runner import GiveUp, Runner, spots
from .world import parse

CLICK_TIME = 0.4        # seconds of each 0.6 s tick it may spend finding a place to click
LOW_HEALTH = 0.25
NO_LOGS = 100           # ticks without a log before giving up
# Parts of your tile to try. The middle can be covered by an NPC standing next to you.
TILE_SPOTS = ((.5, .5), (.5, .75), (.25, .5), (.75, .5), (.5, .25))
SHORTBOWS = {841, 843, 849, 853, 857, 861, 12788}
RAPID = 1


def rhythm(hits, tick, span=24):
    """How the NPCs hit you over the last `span` ticks, as (usual gap in ticks, share of gaps like that)."""
    recent = [t for t in hits if t > tick - span]
    gaps = [b - a for a, b in zip(recent, recent[1:])]
    if len(gaps) < 3:
        return None, 0.0
    usual = max(set(gaps), key=gaps.count)
    return usual, gaps.count(usual) / len(gaps)


def setup_problems(w, hits, near):
    """What would stop 2-tick chopping from working, in plain words. near: teaks seen in reach."""
    out = []
    if len(near) < 2:
        out.append(f"{len(near) or 'No'} teak{'' if len(near) == 1 else 's'} in reach. Stand between the two teaks.")
    if w.weapon not in SHORTBOWS:
        out.append("You aren't holding a shortbow. Wield the magic shortbow, with no arrows.")
    elif w.style != RAPID:
        out.append("Your bow isn't on Rapid. Set it in the combat tab.")
    if w.retaliate is False:
        out.append("Auto Retaliate is off. Turn it on in the combat tab.")
    gap, share = rhythm(hits, w.tick)
    if gap is None:
        out.append("Nothing is hitting you. Spawn the 2 birds with the potato and hit each one once.")
    elif gap != 2 or share < .8:
        out.append(f"The birds aren't hitting on alternate ticks (usual gap: {gap}). Each bird's hits should "
                   "land halfway between the other's. Remove one bird and set it on you again.")
    return out


def watch(feed, ticks=14):
    """Watch the game for a few ticks without clicking. Returns (last world, setup problems)."""
    near, tick, first = set(), None, None
    while first is None or tick - first < ticks:
        w = parse(feed.next_state(tick))
        tick, first = w.tick, w.tick if first is None else first
        near |= {t.key for t in w.trees if t.kind == "teak" and t.reach}
    return w, setup_problems(w, list(feed.hits), near)


class TickRunner(Runner):
    """Same feed, hands, safety stops and score as Runner, with a decision every tick."""

    def __init__(self, *a, clock=time.monotonic, **kw):
        super().__init__(*a, **kw)
        self.brain = self.policy.brain
        self.eyes = Eyes()
        self.near = []          # south-west tile of each tree in reach, in the order they were seen
        self.tile = None
        self.before = None      # what it saw, did and could do on the last tick
        self.dry = 0
        self.walk = (TILE_SPOTS[0], True)   # part of the tile and Shift that worked last time
        self.clock = clock
        self.until = 0.0
        self.stats.update(hit_ticks=0, late_ticks=0)

    def step(self, w):
        self.until = self.clock() + CLICK_TIME
        self.guard(w)
        ticks = w.tick - self.before["tick"] if self.before else 1
        for t in range(w.tick - ticks + 1, w.tick + 1):
            hit = t in self.feed.hits
            self.stats["hit_ticks"] += hit
            self.eyes.passed(hit)
        for t in w.trees:
            if t.reach and t.kind in self.kinds and t.key not in self.near:
                self.near.append(t.key)
        logs = int(self.before is not None and w.xp > self.before["xp"])
        self.record(w, ticks, logs)
        if not self.near:
            self.before = dict(tick=w.tick, xp=w.xp)
            self.dry += ticks
            return
        if ticks > 1:       # the game or this PC was too slow, so it did nothing on those ticks
            self.stats["late_ticks"] += ticks - 1
            self.eyes.act(NOTHING)
        up = [w.tree(k) is not None for k in self.near]
        seen = self.eyes.look(up, w.log_count, w.free)
        a = self.brain.choose(seen, self.eyes.can)
        self.stats["decisions"] += 1
        self.saw = None
        done = self.do(w, a)
        extra = {} if done == a else dict(wanted=NAMES[a], showed=self.saw)
        self.eyes.act(done)
        self.before = dict(tick=w.tick, xp=w.xp, seen=seen, did=done, logs=w.log_count, hp=w.hp,
                           hit=w.tick in self.feed.hits, extra=extra)

    def guard(self, w):
        for m in self.feed.take_messages():
            if "need an axe" in m or "do not have an axe" in m:
                raise GiveUp("the game says you need an axe")
        if w.hp is not None and w.hp_max and w.hp <= max(5, w.hp_max * LOW_HEALTH):
            raise GiveUp(f"your health is low ({w.hp} of {w.hp_max})")
        self.tile = self.tile or (w.x, w.y)
        if (w.x, w.y) != self.tile:
            raise GiveUp("you're not on the tile you started on any more")
        if w.full and not w.log_count:
            raise GiveUp("your inventory is full of things that aren't logs")
        if self.dry >= NO_LOGS:
            raise GiveUp(f"no logs for {NO_LOGS} ticks; run '1 Check.cmd' to see what's wrong")

    def do(self, w, a):
        """Do it, and return what was really done."""
        if self.dry_run:
            return a
        if a == DROP and not self.drop_some(w):
            a = GROUND      # does the same for the rhythm
        if a == GROUND:
            return GROUND if self.click_ground(w) else NOTHING
        if a in (SAME, OTHER):
            tree = w.tree(self.near[self.eyes.which(a)])
            return a if tree.box is not None and self.click_tree(w, tree) else NOTHING
        return a

    def click(self, xy, ok, shift=False, counts=True):
        if self.clock() >= self.until:
            return False
        return super().click(xy, ok, shift=shift, counts=counts)

    def click_ground(self, w):
        if w.my_tile is None:
            raise GiveUp("your own tile isn't on screen")
        first, shift = self.walk
        for s in (shift, not shift):
            for part, xy in spots(w.my_tile, w.canvas, first, TILE_SPOTS):
                if self.click(xy, lambda h: h["option"] == "Walk here", shift=s, counts=False):
                    self.walk = part, s
                    return True
        self.stats["refused"] += 1
        return False

    def record(self, w, ticks, logs):
        """One row for the tick that just ended: enough to learn from later."""
        if self.before is None or "did" not in self.before:
            return
        b = self.before
        self.brain.got(logs)
        self.dry = 0 if logs else self.dry + ticks
        self.write(dict(t="tick", tick=b["tick"], saw=b["seen"], hit=b["hit"], do=NAMES[b["did"]],
                        log=logs, ticks=ticks, inv_logs=b["logs"], hp=b["hp"], **b["extra"]))

    def finish(self, w, result):
        self.record(w, 1, int(self.before is not None and w.xp > self.before["xp"]))
        self.before = None

    def score(self):
        ticks = max(1, self.stats["ticks"])
        return dict(super().score(), hit_percent=round(100 * self.stats["hit_ticks"] / ticks, 1),
                    late_ticks=self.stats["late_ticks"], hours_practised=round(self.brain.ticks * .6 / 3600, 1))
