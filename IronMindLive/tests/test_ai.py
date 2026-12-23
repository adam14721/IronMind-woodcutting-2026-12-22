import io
import json

import pytest

from ironlive import world
from ironlive.feed import Feed
from ironlive.learner import Learner, practise
from ironlive.policy import LearningAI
from ironlive.practice import Practice, Rules
from ironlive.runner import GiveUp
from ironlive.school import FULL, exam, teach
from ironlive.tick_runner import TickRunner, rhythm, watch

from fake_tick_game import FakeTickGame, FakeTickHands


def play(ticks, tmp_path=None, brain=None, **kw):
    game = FakeTickGame(**kw)
    feed = Feed(game.port)
    feed.start()
    out = io.StringIO()
    policy = LearningAI(brain)
    run = TickRunner(feed, FakeTickHands(game, feed), policy, out, kinds=("teak",))
    try:
        run.run(ticks)
    finally:
        game.stop.set()
        feed.close()
    return game, run, [json.loads(x) for x in out.getvalue().splitlines()]


# ---------------------------------------------------------------- the practice rules

def rolls(act, other, ticks=40000, **rules):
    """Chances at a log per tick, doing `act` right after a bird hits you and `other` on the rest."""
    g = Practice(Rules(per_tree=10**9, junk=0, **rules), 1)
    for _ in range(ticks):
        g.logs = 0
        g.step(act if g.hit else other)
    return g.rolls / ticks


def test_two_tick_rhythm_doubles_the_rolls():
    assert rolls(("chop", 0), ("ground", None)) == pytest.approx(1 / 2, abs=.01)


def test_plain_chopping_rolls_every_four_ticks_and_hits_dont_change_that():
    for birds in ((), (0, 2)):
        g = Practice(Rules(per_tree=10**9, junk=0, hit_times=birds), 1)
        g.step(("chop", 0))
        for _ in range(4000):
            g.logs = 0
            g.step(("wait", None))
        assert g.rolls / 4000 == pytest.approx(1 / 4, abs=.01)


def test_wrong_side_of_the_hit_earns_nothing():
    g = Practice(Rules(per_tree=10**9), 1)
    for _ in range(4000):
        g.step(("ground", None) if g.hit else ("chop", 0))
    assert g.rolls <= 1001      # no better than one roll in four ticks


def test_a_bow_that_isnt_on_rapid_is_worse_than_plain_chopping():
    assert rolls(("chop", 0), ("ground", None), flinch=2) < 1 / 5


def test_a_normal_tree_falls_after_fifty_ticks_of_chopping():
    g = Practice(Rules(chance=1, junk=0, hit_times=()), 1)
    fell = []
    for t in range(200):
        g.logs = 0
        g.step(("chop", 0) if g.doing is None else ("wait", None))
        fell += [t] if g.up[0] == t + g.r.respawn else []
    assert fell[0] in range(50, 58)                     # the first log after the clock passes 50
    assert fell[1] - fell[0] in range(66, 74)           # 16 ticks as a stump, then the same again


def test_a_normal_tree_never_falls_to_the_two_tick_rhythm():
    g = Practice(Rules(chance=1, junk=0), 1)
    for _ in range(4000):
        g.logs = 0
        g.step(("chop", 0) if g.hit else ("ground", None))
    assert g.total >= 1990 and g.up == [0, 0]           # its clock goes up one tick and down the next


def test_potato_trees_fall_after_a_set_number_of_logs():
    g = Practice(Rules(chance=1, junk=0, trees=1, per_tree=2, respawn=10), 1)
    before = 0
    while g.standing(0):
        before = g.total
        g.step(("chop", 0) if g.hit else ("ground", None))
    assert (before, g.total, g.up[0] - g.tick) == (1, 2, 9)


# ---------------------------------------------------------------- learning

def test_it_learns_from_nothing(tmp_path):
    file = tmp_path / "b.json"
    before = practise(Learner(seed=3), Practice(Rules(), 5), 20000, learn=False)    # logs a minute
    teach(file, ticks=300_000, seed=3, say=lambda *_: None)
    after = practise(Learner.load(file), Practice(Rules(), 5), 20000, learn=False)
    assert before < 9 and after > 15        # plain chopping gets about 11.6


def test_the_ai_that_ships_is_the_good_one():
    scores = exam(LearningAI().brain)
    assert scores["two birds"] > 165_000 and scores["no birds"] > 80_000 and scores[FULL] > 150_000


# ---------------------------------------------------------------- playing over the real feed

def test_it_plays_the_rhythm_through_the_feed():
    game, run, rows = play(600)
    s = run.score()
    assert s["logs"] == game.game.total and s["xp"] == 85 * s["logs"]
    late = s["late_ticks"]
    assert s["logs"] > 150 or late > 30, s      # plain chopping gets about 110 in this time
    assert s["hit_percent"] == pytest.approx(50, abs=3)
    assert {r["do"] for r in rows} >= {"chop same tree", "click ground", "drop logs"}
    assert sum(r["log"] for r in rows) == s["logs"]
    assert all(k in rows[0] for k in ("saw", "hit", "hp"))


def test_it_finds_a_way_to_click_its_own_tile():
    _, run, _ = play(200, walk_needs_shift=True, bird_on_tile=True)
    assert run.score()["logs"] > 20


@pytest.mark.parametrize("drop", ["left", "shift"])
def test_it_finds_out_how_to_drop(drop):
    game, run, rows = play(300, drop=drop, logs=24)
    logs = run.score()["logs"]
    assert logs > 40 and 24 + logs - len(game.slots) > 40       # it may carry them, as long as it never fills up
    assert not any("wanted" in r for r in rows[8:])


def test_it_says_so_when_logs_cannot_be_dropped():
    with pytest.raises(GiveUp, match="doesn't offer Drop on your logs: it showed 'Use'"):
        play(300, drop="never", logs=6)


def test_it_stops_on_low_health():
    with pytest.raises(GiveUp, match="health is low"):
        play(400, hp_loss=1)


def test_it_stops_when_you_are_moved():
    game = FakeTickGame()
    feed = Feed(game.port)
    feed.start()
    run = TickRunner(feed, FakeTickHands(game, feed), LearningAI(), io.StringIO(), kinds=("teak",))
    w = world.parse(feed.next_state(None))
    run.guard(w)
    game.x = 51
    with pytest.raises(GiveUp, match="tile you started on"):
        run.guard(world.parse(feed.next_state(feed.next_state(w.tick)["tick"])))
    game.stop.set()
    feed.close()


@pytest.mark.parametrize("kw, words", [
    ({}, None),
    (dict(weapon=1359), "shortbow"),
    (dict(style=0), "Rapid"),
    (dict(retaliate=False), "Auto Retaliate"),
    (dict(rules=Rules(hit_times=())), "Nothing is hitting you"),
    (dict(rules=Rules(hit_times=(0, 1))), "alternate"),
    (dict(rules=Rules(hit_times=(0,))), "alternate"),
])
def test_setup_check(kw, words):
    game = FakeTickGame(**kw)
    feed = Feed(game.port)
    feed.start()
    _, problems = watch(feed, 16)
    game.stop.set()
    feed.close()
    assert (problems == []) if words is None else any(words in p for p in problems), problems


def test_rhythm():
    assert rhythm([1, 3, 5, 7, 9], 10) == (2, 1.0)
    assert rhythm([1, 5], 10) == (None, 0.0)
