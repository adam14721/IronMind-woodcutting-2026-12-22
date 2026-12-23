"""Teaches the AI in the practice game, from knowing nothing, and scores it there."""
import random
import time

from .learner import Learner, practise
from .practice import Practice, Rules

XP = 85     # per teak log
LESSON = 5000   # ticks
SHORT = 100
TEST_SEED = 99

# What it's tested on. Two birds hitting on alternate ticks, with normal trees, matters most. The other
# cases are there so it still does something sensible when a click is late or the birds stop.
POTATO = dict(per_tree=2, respawn=10)   # the tree settings used up to 22 December: 2 logs, 6 seconds
TESTS = {
    "two birds": (Rules(), 1.0),
    "two birds, trees of 2 logs": (Rules(**POTATO), .5),
    "two birds, 3% of clicks late": (Rules(late=.03), 1.0),
    "two birds, one tick apart": (Rules(hit_times=(0, 1)), .2),
    "one bird": (Rules(hit_times=(0,)), .2),
    "no birds": (Rules(hit_times=()), .2),
}
FULL = "first 30 seconds with a full inventory"
FULL_WEIGHT = .5


def test(brain, rules, ticks=30000):
    """XP an hour at the 1x rate, playing its best and learning nothing."""
    explore, brain.explore = brain.explore, 0
    try:
        return practise(brain, Practice(rules, TEST_SEED), ticks, learn=False) * 60 * XP
    finally:
        brain.explore = explore


def test_full(brain, tries=100, ticks=50):
    """The same, for short games that start with no free slots."""
    explore, brain.explore = brain.explore, 0
    try:
        logs = sum(practise(brain, Practice(Rules(), seed, logs=28), ticks, learn=False) for seed in range(tries))
        return logs / tries * 60 * XP
    finally:
        brain.explore = explore


def exam(brain):
    return {**{name: test(brain, rules) for name, (rules, _) in TESTS.items()}, FULL: test_full(brain)}


def grade(scores):
    return sum(scores[name] * weight for name, (_, weight) in TESTS.items()) + scores[FULL] * FULL_WEIGHT


def random_rules(rng):
    """Every lesson has slightly different rules, so it can't rely on the practice game being exact."""
    birds = rng.choices([(0, 2), (0, 1), (0,), ()], (70, 10, 10, 10))[0]
    trees = (dict(respawn=rng.choice((14, 15, 16, 17)), lasts=rng.choice((40, 50, 60))) if rng.random() < .6 else
             dict(per_tree=rng.choice((1, 2, 2, 2, 3)), respawn=rng.choice((9, 10, 11))))
    return Rules(chance=rng.uniform(.4, .85), **trees, hit_times=birds, late=rng.choice((0, 0, .02, .05)),
                 junk=rng.choice((1, 2, 3, 4, 6)))


def teach(file, ticks=1_500_000, seed=1, say=print):
    """Learn from nothing, and keep the version that did best in the exam."""
    rng = random.Random(seed)
    brain = Learner(seed=seed)
    best = None
    began = time.monotonic()
    tests = {0, 10_000, 25_000, 50_000, 100_000, *range(200_000, ticks + 1, 100_000), ticks}
    for done in range(0, ticks + 1, LESSON):
        if done in tests:
            scores = exam(brain)
            new = best is None or grade(scores) > grade(best)
            if new:
                best = scores
                brain.save(file, practice_scores={k: round(v) for k, v in scores.items()}, seed=seed)
            say(f"after {done * .6 / 3600:>5.1f} hours of game time: {scores['two birds']:>8,.0f} XP/hour"
                + ("  (best so far)" if new and done else ""))
        left = 1 - done / ticks
        brain.explore, brain.rate = .3 * left + .02, .1 * left + .005
        # Some short lessons, so it often meets a full or half full inventory.
        practise(brain, Practice(random_rules(rng), rng.random()), LESSON - 10 * SHORT)
        for _ in range(10):
            practise(brain, Practice(random_rules(rng), rng.random(), logs=rng.choice((28, 28, rng.randrange(28)))), SHORT)
    say(f"Took {time.monotonic() - began:.0f} seconds.")
    return best
