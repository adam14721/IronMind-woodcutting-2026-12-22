"""Players. A policy is asked what to do whenever you are not busy. It answers with one of:

    ("chop", tree_key)   ("drop", None)   ("wait", None)

"drop" means drop every log. The learning AI is different: it acts every tick, so it plays
through tick_runner.py with what it learned in brain/teak.json.
"""
from pathlib import Path

from .learner import Learner

BRAIN = Path(__file__).resolve().parent.parent / "brain" / "teak.json"


class NearestTree:
    """The score to beat: chop the nearest tree it's allowed to cut, drop everything when full."""

    name = "nearest"

    def choose(self, world, choices):
        if world.full and ("drop", None) in choices:
            return ("drop", None)
        return next((c for c in choices if c[0] == "chop"), ("wait", None))   # nearest first


class LearningAI:
    name = "ai"

    def __init__(self, brain=None):
        self.brain = brain or Learner.load(BRAIN)


POLICIES = {p.name: p for p in (NearestTree, LearningAI)}
