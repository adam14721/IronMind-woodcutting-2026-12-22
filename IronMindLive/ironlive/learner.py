"""The learning player. It isn't told how tick manipulation works. Each tick it looks at a few
things it can see, picks something to do, and remembers how many logs that led to (Q-learning).

What it sees each tick:
  - how long ago an NPC last hit you, and how far apart the last two hits were
  - what it did on the last three ticks
  - which of the trees in reach are standing
  - whether you have logs to drop and whether your inventory is nearly full
What it can do: chop the same tree, chop another tree, click your own tile, drop logs, or nothing.
"""
import json
import random
from pathlib import Path

SAME, OTHER, GROUND, DROP, NOTHING = range(5)
NAMES = ("chop same tree", "chop other tree", "click ground", "drop logs", "nothing")
SHORT = {SAME: "c", OTHER: "c", GROUND: "g", DROP: "g", NOTHING: "n"}
FAR = 4         # hits this many ticks ago or more all look the same
AHEAD = 0.95    # how much logs a tick later count compared with logs now
BORED = 40      # ticks without a log before it starts trying other things
VERSION = 1


class Eyes:
    """Turns ticks into the few things the AI looks at."""

    def __init__(self):
        self.ago = self.gap = FAR
        self.did = "nnn"
        self.tree = 0       # index of the tree it chopped last
        self.up, self.can = (), ()

    def passed(self, hit):
        """One game tick went by. Did an NPC hit you on it?"""
        self.ago = min(FAR, self.ago + 1)
        if hit:
            self.gap, self.ago = self.ago, 0

    def look(self, up, logs, free):
        """up: for each tree in reach, is it standing?"""
        self.up = up
        same = up[self.tree]
        other = any(u for i, u in enumerate(up) if i != self.tree)
        bag = 2 if free <= 1 else 1 if logs else 0
        self.can = [a for a, ok in ((SAME, same and free > 0), (OTHER, other and free > 0),
                                    (GROUND, True), (DROP, logs > 0), (NOTHING, True)) if ok]
        return f"{self.ago}{self.gap}{self.did}{int(same)}{int(other)}{bag}"

    def which(self, a):
        """The tree an action is about."""
        if a == OTHER:
            return next(i for i, u in enumerate(self.up) if u and i != self.tree)
        return self.tree

    def act(self, a):
        """Remember what was done on this tick."""
        self.tree = self.which(a)
        self.did = self.did[1:] + SHORT[a]


class Learner:
    def __init__(self, explore=0.0, rate=0.05, seed=None):
        self.q = {}         # what it sees -> expected logs for each action
        self.explore, self.rate = explore, rate
        self.rng = random.Random(seed)
        self.ticks = 0      # ticks it has learned from, in practice and in the game
        self.live_ticks = 0
        self.dry = 0        # ticks since the last log

    def row(self, seen):
        r = self.q.get(seen)
        if r is None:
            r = self.q[seen] = [0.0] * len(NAMES)
        return r

    def choose(self, seen, can):
        if self.rng.random() < (max(.5, self.explore) if self.dry > BORED else self.explore):
            return self.rng.choice(can)
        r = self.row(seen)
        return max(can, key=r.__getitem__)

    def got(self, logs):
        self.dry = 0 if logs else self.dry + 1

    def learn(self, seen, a, logs, then, can):
        best = max(map(self.row(then).__getitem__, can))
        r = self.row(seen)
        r[a] += self.rate * (logs + AHEAD * best - r[a])
        self.ticks += 1

    def save(self, file, **notes):
        file = Path(file)
        file.parent.mkdir(parents=True, exist_ok=True)
        new = file.with_suffix(".new")
        new.write_text(json.dumps(dict(
            version=VERSION, ticks=self.ticks, live_ticks=self.live_ticks, notes=notes, actions=NAMES,
            q={k: [round(v, 5) for v in r] for k, r in sorted(self.q.items())}), indent=1), encoding="utf-8")
        new.replace(file)

    @classmethod
    def load(cls, file, **kw):
        d = json.loads(Path(file).read_text(encoding="utf-8"))
        if d["version"] != VERSION:
            raise ValueError(f"{file} is from another version of the AI")
        me = cls(**kw)
        me.q, me.ticks, me.live_ticks = d["q"], d["ticks"], d["live_ticks"]
        return me


def look(game, eyes):
    return eyes.look([game.standing(i) for i in range(game.r.trees)], game.logs, game.free)


def practise(brain, game, ticks, learn=True):
    """Play in the practice game. Returns logs per 100 ticks (a minute)."""
    eyes, start, brain.dry = Eyes(), game.total, 0
    seen = look(game, eyes)
    for _ in range(ticks):
        a = brain.choose(seen, eyes.can)
        eyes.act(a)
        logs = game.step({SAME: ("chop", eyes.tree), OTHER: ("chop", eyes.tree), GROUND: ("ground", None),
                          DROP: ("drop", 4), NOTHING: ("wait", None)}[a])
        brain.got(logs)
        eyes.passed(game.hit)
        then = look(game, eyes)
        if learn:
            brain.learn(seen, a, logs, then, eyes.can)
        seen = then
    return 100 * (game.total - start) / ticks
