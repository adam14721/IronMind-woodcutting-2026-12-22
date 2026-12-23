"""A practice copy of your server's rules for chopping while NPCs hit you, one step per game tick.
It lets the AI try things thousands of times faster than the game. Nothing here is told to the AI:
it only sees what the feed would show it, and the logs it gets.

Copied from the server's Woodcutting.kt, PlayerRetaliateScript.kt, PvNCombat.kt and NvPCombat.kt:
  - One timer is shared by chopping and fighting. Chopping rolls for a log only on the tick the
    timer runs out, and then starts it again for 4 ticks.
  - When an NPC hits you and you aren't busy with something, you turn to fight back. If the timer
    has run out, that restarts it at only 1 tick (short bow on Rapid).
  - Clicking the ground or dropping an item makes you not busy.
  - With the potato's tree settings on normal, a tree has a clock that goes up on every tick you
    chop and down on every tick you don't. Once it has passed 50, the next log fells the tree.
"""
import random
from dataclasses import dataclass

CHOP_DELAY = 3
SLOTS = 28


def log_chance(level, low=60, high=190):
    """Chance of a teak log on each roll. 60 and 190 are for the dragon, infernal and 3rd age axes;
    a rune axe has 55 and 164, and a crystal one 60 and 200."""
    rate = int(low * (99 - level) / 98 + high * (level - 1) / 98 + 0.5)
    return (1 + rate) / 256


@dataclass
class Rules:
    chance: float = log_chance(99)
    per_tree: int = 0       # logs before a tree falls (potato setting), or 0 for the normal clock
    lasts: int = 50         # ticks of chopping on that clock
    respawn: int = 16       # ticks before a tree is back
    trees: int = 2          # teaks you can reach without moving
    hit_times: tuple = (0, 2)   # when each bird attacks, out of every 4 ticks
    flinch: int = 1         # 1 = short bow on Rapid; 2 = most other weapons
    attack_delay: int = 3
    late: float = 0.0       # chance that a click reaches the server a tick late
    junk: int = 4           # slots taken by the axe and so on


class Practice:
    def __init__(self, rules=None, seed=None, logs=0):
        self.r = rules or Rules()
        self.rng = random.Random(seed)
        self.tick = 0
        self.timer = -1
        self.doing = None       # None, ("npc",) or ("tree", index, "first" or "chop")
        self.up = [0] * self.r.trees            # tick each tree is standing again
        self.left = [self.r.per_tree] * self.r.trees
        self.clock = [None] * self.r.trees      # ticks of chopping on each tree
        self.chopped = [-9] * self.r.trees      # tick each tree was last chopped
        self.logs = min(logs, SLOTS - self.r.junk)
        self.total = 0
        self.rolls = 0
        self.hit = False
        self.waiting = None     # a click that is running late

    @property
    def free(self):
        return SLOTS - self.r.junk - self.logs

    def standing(self, i):
        return self.up[i] <= self.tick

    def step(self, action):
        """action: ("chop", i), ("ground", None), ("drop", how many) or ("wait", None).
        Returns how many logs that tick gave."""
        now, self.waiting = self.waiting, None
        if self.rng.random() < self.r.late:
            self.waiting = action
        else:
            now = action
        if now:
            self._input(*now)
        # NPCs attack before players act. Both the hit and your fighting back land this tick.
        self.hit = False
        for at in self.r.hit_times:
            if self.tick % 4 == at:
                self.hit = True
                self._hit_back()
        self._run_clocks()
        before = self.total
        self._act()
        self.tick += 1
        return self.total - before

    def _input(self, kind, arg):
        if kind == "chop" and self.standing(arg):
            self.doing = ("tree", arg, "first")
        elif kind == "ground":
            self.doing = None
        elif kind == "drop":
            self.logs = max(0, self.logs - arg)
            self.doing = None

    def _hit_back(self):
        if self.doing is not None:
            return
        if self.timer < self.tick:
            self.timer = self.tick + self.r.flinch
        self.doing = ("npc",)

    def _run_clocks(self):
        for i, clock in enumerate(self.clock):
            if clock is not None:
                clock += 1 if self.chopped[i] == self.tick - 1 else -1
                self.clock[i] = clock if clock > 0 else None

    def _falls(self, i):
        """A log just came off tree i. Does that fell it?"""
        if not self.r.per_tree:
            return self.clock[i] >= self.r.lasts
        self.left[i] -= 1
        return self.left[i] <= 0

    def _act(self):
        if self.doing is None:
            return
        if self.doing[0] == "npc":
            if self.timer <= self.tick:
                self.timer = self.tick + self.r.attack_delay
                self.doing = None       # no arrows, so the fight ends here
            return
        _, i, stage = self.doing
        if not self.standing(i) or self.free <= 0:
            self.doing = None
            return
        if stage == "first" and self.timer < self.tick:
            self.timer = self.tick + CHOP_DELAY
            return
        self.doing = ("tree", i, "chop")
        self.chopped[i] = self.tick
        if self.clock[i] is None:
            self.clock[i] = 0
        if self.timer < self.tick:
            self.timer = self.tick + CHOP_DELAY
        elif self.timer == self.tick:
            self.rolls += 1
            if self.rng.random() < self.r.chance:
                self.logs += 1
                self.total += 1
                if self._falls(i):
                    self.left[i], self.clock[i] = self.r.per_tree, None
                    self.up[i] = self.tick + self.r.respawn
