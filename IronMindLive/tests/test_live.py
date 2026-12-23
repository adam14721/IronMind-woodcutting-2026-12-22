import io
import json
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
from fake_game import FakeGame, FakeHands  # noqa: E402

from ironlive import runner as R  # noqa: E402
from ironlive import world as W  # noqa: E402
from ironlive.feed import Feed, FeedLost  # noqa: E402
from ironlive.policy import NearestTree  # noqa: E402
from ironlive.runner import BLOCK_TICKS, GiveUp, Runner  # noqa: E402

TEAK, YEW, MAPLE = ("Teak tree", 6333), ("Yew tree", 1515), ("Maple tree", 1517)


def play(ticks=300, policy=None, kinds=tuple(W.LEVELS), **kw):
    game = FakeGame(**kw)
    feed = Feed(game.port)
    feed.start()
    out = io.StringIO()
    run = Runner(feed, FakeHands(game, feed), policy or NearestTree(), out, kinds=kinds)
    try:
        run.run(ticks)
    finally:
        game.stop.set()
        feed.close()
    return game, run, [json.loads(x) for x in out.getvalue().splitlines()]


def test_chops_nearest_then_the_other_and_drops_when_full():
    game, run, rows = play(600, trees={(52, 50): TEAK, (47, 50): MAPLE}, junk=20)
    s = run.score()
    trees = [c[2][1] for c in game.clicks if c[2][0] == "tree"]
    assert trees[0] == (52, 50) and (47, 50) in trees
    assert set(s["by_tree"]) == {"teak", "maple"}
    results = {r["result"] for r in rows}
    assert {"tree gone", "inventory full", "dropped", "waited"} & results >= {"tree gone", "inventory full", "dropped"}
    # Only full inventories get dropped, and the junk is never touched.
    assert all(r["state"]["free"] == 0 for r in rows if r["action"]["do"] == "drop")
    assert sum(i == 995 for i in game.inv.values()) == 20
    assert s["xp"] == s["logs"] * 85 and s["logs"] > 30


def test_records_are_complete_and_add_up():
    _, run, rows = play(300, trees={(52, 50): TEAK})
    assert sum(r["xp"] for r in rows) == run.score()["xp"]
    assert sum(r["ticks"] for r in rows) == run.stats["ticks"]
    for r in rows:
        assert r["action"] in r["choices"] and r["next"]["xp"] - r["state"]["xp"] == r["xp"]


def test_ignores_trees_above_your_level():
    game, run, _ = play(60, trees={(51, 50): YEW})
    assert not game.clicks and run.score()["logs"] == 0


def test_only_cuts_the_chosen_tree_and_waits_for_it():
    game, run, rows = play(200, trees={(51, 50): MAPLE, (54, 50): TEAK}, kinds=("teak",), respawn=20)
    assert {c[2][1] for c in game.clicks if c[2][0] == "tree"} == {(54, 50)}
    assert set(run.score()["by_tree"]) == {"teak"}
    assert any(r["action"]["do"] == "wait" for r in rows)
    assert all(c.get("tree", "teak") == "teak" for r in rows for c in r["choices"])


def test_three_teaks_partly_hidden_among_other_trees():
    """Adam's spot: two teaks beside you, a third further off, other trees close behind."""
    a, b, c = (49, 50), (51, 50), (55, 48)
    shown = {b: lambda fx, fy: fx > .55 and fy < .5,      # leaning: only the leaves, off to one side
             c: lambda fx, fy: fx < .45 and fy > .6}      # only the trunk shows
    game, run, rows = play(500, trees={a: TEAK, b: TEAK, c: TEAK, (50, 52): ("Tree", 1511), (52, 51): ("Tree", 1511)},
                           kinds=("teak",), respawn=30, shown=shown)
    cut = [x[2][1] for x in game.clicks if x[2][0] == "tree"]
    assert set(cut) == {a, b, c}
    assert set(run.score()["by_tree"]) == {"teak"}
    assert not any(r["result"] == "couldn't click it" for r in rows)
    # Once it knows where a tree can be clicked, it goes straight there.
    assert run.stats["refused"] <= 2 * len(R.SPOTS)


def test_reads_the_tree_choice():
    assert W.parse_kinds(" Teak ") == ("teak",)
    assert W.parse_kinds("mahogany, teak") == ("teak", "mahogany")
    assert W.parse_kinds("any") == tuple(W.LEVELS)
    for bad in ("", "tek", "teak, banana"):
        with pytest.raises(ValueError):
            W.parse_kinds(bad)


def test_leaves_a_tree_that_does_nothing_and_tries_another():
    game, _, rows = play(100, trees={(51, 50): TEAK, (54, 50): TEAK}, dead=[(51, 50)])
    first = next(r for r in rows if r["action"]["do"] == "chop")
    assert first["result"] == "nothing happened"
    dead = [c[0] for c in game.clicks if c[2][1] == (51, 50)]
    assert all(b - a >= BLOCK_TICKS for a, b in zip(dead, dead[1:]))
    assert any(c[2][1] == (54, 50) for c in game.clicks)


def test_never_clicks_when_something_covers_the_tree():
    game, run, rows = play(60, trees={(51, 50): TEAK}, covered=[(51, 50)])
    assert not game.clicks and run.score()["refused_clicks"] > 0
    assert rows[0]["saw"]["option"] == "Walk here"


def test_holds_shift_when_left_click_is_use():
    game, run, _ = play(200, trees={(51, 50): TEAK}, junk=24, drop="Use")
    assert run.drop_shift and run.score()["logs"] > 8


def test_gives_up_when_logs_cannot_be_dropped():
    with pytest.raises(GiveUp, match="doesn't offer Drop"):
        play(300, trees={(51, 50): TEAK}, junk=26, drop="Use", shift_drop="Use")


def test_gives_up_when_full_of_other_items():
    with pytest.raises(GiveUp, match="aren't logs"):
        play(50, trees={(51, 50): TEAK}, junk=28)


@pytest.mark.parametrize("kw,why", [(dict(world=302), "world 302"), (dict(feed_version=None), "old Skill Recorder")])
def test_refuses_another_world_or_an_old_client(kw, why):
    with pytest.raises(GiveUp, match=why):
        play(50, trees={(51, 50): TEAK}, **kw)


def test_stops_when_the_client_goes_away():
    game = FakeGame({(51, 50): TEAK})
    feed = Feed(game.port)
    feed.start()
    feed.next_state(None)
    game.stop.set()
    with pytest.raises(FeedLost):
        tick = None
        while True:
            tick = feed.next_state(tick, timeout=1)["tick"]


def test_tree_names():
    assert [W.kind_of(n) for n in ("Tree", "Oak", "Willow tree", "Mahogany tree", "Dead tree")] == [
        "normal", "oak", "willow", "mahogany", "normal"]
