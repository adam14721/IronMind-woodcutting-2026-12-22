"""Players. A policy is asked what to do whenever you are not busy. It answers with one of:

    ("chop", tree_key)   ("drop", None)   ("wait", None)

"drop" means drop every log. The learning AI will be another class with the same choose().
"""


class NearestTree:
    """The score to beat: chop the nearest tree your level allows, drop everything when full."""

    name = "nearest"

    def choose(self, world, choices):
        if world.full and ("drop", None) in choices:
            return ("drop", None)
        return next((c for c in choices if c[0] == "chop"), ("wait", None))   # nearest first


POLICIES = {p.name: p for p in (NearestTree,)}
