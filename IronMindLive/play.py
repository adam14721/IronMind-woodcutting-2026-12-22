"""IronMind Live. LOCAL RSMOD SERVER ONLY.

  python play.py check                     safety checks, find the game view, list the trees. No clicks.
  python play.py play [--policy nearest|ai] [--minutes 10]
  python play.py learn                     watch the AI learn in the practice game. The real game isn't needed.
  python play.py runs                      compare the runs so far
  python play.py tree [teak]               choose which trees to cut (or "teak, mahogany", or "any")

Stop it with F8, by moving the mouse, or by clicking another window.
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

from ironlive.paths import server_folder
from ironlive.world import parse_kinds

HERE = Path(__file__).resolve().parent
RUNS = HERE / "runs"
SETTINGS = HERE / "settings.json"
DEFAULT_TREE = "teak"
SAFETY_EVERY = 3    # seconds


def chosen_tree():
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8"))["tree"]
    except (OSError, ValueError, KeyError):
        return DEFAULT_TREE


def choose_tree(text):
    from ironlive.world import ANY, LEVELS
    if not text:
        print(f"Cutting now: {chosen_tree()}")
        text = input(f"Which trees? Type {ANY}, {', '.join(LEVELS)}, or a few with commas: ")
    parse_kinds(text)
    text = ", ".join(k.strip().lower() for k in text.split(",") if k.strip())
    SETTINGS.write_text(json.dumps({"tree": text}, indent=2), encoding="utf-8")
    print(f"It will now cut: {text}")


def tree_settings():
    """The potato's tree settings, so runs are only compared with runs under the same rules."""
    server = server_folder()
    file = server / ".data/dev-potato/tree-settings.properties" if server else None
    if file is None or not file.is_file():
        return {}
    lines = file.read_text().splitlines()
    pairs = dict(x.split("=", 1) for x in lines if "=" in x and not x.startswith("#"))
    return {k: pairs[k] for k in sorted(pairs) if k != "log_events"}


def connect():
    from ironlive import safety
    from ironlive.feed import Feed
    safety.check_network()
    hwnd = safety.find_client_window()
    try:
        feed = Feed()
    except OSError:
        raise SystemExit("The Skill Recorder's live feed isn't running. Start the client with "
                         "'Start RSProx.cmd', and tick 'Live feed' in the Skill Recorder settings.")
    feed.start()
    return hwnd, feed


def remember(text):
    """Keep why something didn't start, so it can be looked up later."""
    RUNS.mkdir(exist_ok=True)
    with open(RUNS / "messages.log", "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")


def session(args, playing):
    from ironlive import console
    print("This window gets out of the way now and comes back when it's done.")
    try:
        with console.out_of_the_way():
            play_session(args, playing)
    except SystemExit as e:
        remember(f"{args.command} {args.policy}: {e}")
        raise


def play_session(args, playing):
    import ctypes
    from ironlive import console, safety, world
    from ironlive.feed import FEED_VERSION, FeedLost
    from ironlive.hands import Hands, Stop
    from ironlive.policy import POLICIES
    from ironlive.runner import GiveUp, Runner
    from ironlive.tick_runner import TickRunner, watch
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except OSError:
        pass    # already set
    try:
        hwnd, feed = connect()
        print("Local-only checks passed: the client is on your RSMod server and no live game is connected.")
        if not safety.bring_to_front(hwnd):
            raise Stop("the game window didn't come to the front. Click on the game when it asks you to")
        state = feed.next_state(None, timeout=5)
        if state.get("world") != 1 or state.get("feed") != FEED_VERSION:
            raise GiveUp("this client has the old Skill Recorder. Close RSProx and RuneLite, then use 'Start RSProx.cmd'")
        w = world.parse(state)
        hands = Hands(hwnd, feed)
        console.when_closed(hands.let_go)
        origin, scale = hands.calibrate(w)
    except (safety.NotLocal, FeedLost, GiveUp, Stop) as e:
        raise SystemExit(f"Not starting: {e}")
    print(f"Game view found at {origin[0]:.0f}, {origin[1]:.0f} (scale {scale[0]:.2f} x {scale[1]:.2f}).")
    kinds = world.parse_kinds(args.tree)
    print(f"Woodcutting {w.level}, {w.free} free slots. Set to cut: {args.tree}. Trees in range:")
    for t in w.trees:
        note = "" if t.box else " (off screen)"
        note += "" if world.LEVELS[t.kind] <= w.level else " (level too low)"
        note += "" if t.kind in kinds else " (will leave alone)"
        print(f"  {t.kind:<9} {t.dist:>2} tiles away{note}")
    if not any(t.kind in kinds and world.LEVELS[t.kind] <= w.level for t in w.trees):
        print(f"\nNo standing {args.tree} tree you can cut within 20 tiles. If they are only stumps, try again in a moment.")
        return
    if not playing or args.policy == "ai":
        print("\nWatching for 8 seconds to see if you're set up for the AI's tick manipulation...")
        try:
            w, problems = watch(feed)
        except FeedLost as e:
            raise SystemExit(f"Not starting: {e}")
        remember(f"setup for the AI: {' '.join(problems) or 'all good'}")
        print("\n".join(f"  - {p}" for p in problems) or "  All good: the birds hit every 2 ticks and your bow is on Rapid.")
        if not playing:
            print("The nearest-tree runs don't need any of that.")
            return
        if problems:
            raise SystemExit("Not starting the AI until that's fixed.")

    policy = POLICIES[args.policy]()
    RUNS.mkdir(exist_ok=True)
    stem = RUNS / f"{time.strftime('%Y-%m-%d_%H-%M-%S')}_{args.policy}"
    last = [time.monotonic()]

    def guard():
        if time.monotonic() - last[0] > SAFETY_EVERY:
            safety.full_check(hwnd)
            last[0] = time.monotonic()

    print(f"\nPlaying '{args.policy}' on {args.tree} for {args.minutes:g} minutes. Stop: F8, move the mouse, or click another window.")
    why = "finished"
    with open(f"{stem}.jsonl", "w", encoding="utf-8") as out:
        kind = TickRunner if args.policy == "ai" else Runner
        run = kind(feed, hands, policy, out, kinds=kinds, safety_check=guard)
        try:
            run.run(round(args.minutes * 100))      # 100 game ticks a minute
        except (Stop, GiveUp, FeedLost, safety.NotLocal, KeyboardInterrupt) as e:
            why = str(e) or "Ctrl+C"
        finally:
            held = hands.let_go()
            remember(f"after the run, still held down: {' and '.join(held) or 'nothing'}")
    if run.first is None:
        raise SystemExit(f"Stopped before it began: {why}")
    score = dict(ended=why, full_run=why == "finished", tree=args.tree, tree_settings=tree_settings(), **run.score())
    Path(f"{stem}.score.json").write_text(json.dumps(score, indent=2), encoding="utf-8")
    print(f"\nStopped: {why}\n{json.dumps(score, indent=2)}")
    if score["xp_rate"] and score["xp_rate"] > 1.1:
        print(f"\nThis account earns {score['xp_rate']:g}x XP. Use 1x for runs you want to compare, "
              "or the level climbs during the run.")


def runs():
    groups = {}
    for f in sorted(RUNS.glob("*.score.json")):
        s = json.loads(f.read_text(encoding="utf-8"))
        if s["full_run"]:
            rules = ", ".join(f"{k}={v}" for k, v in s["tree_settings"].items()) or "unknown"
            groups.setdefault((s.get("tree", "any"), rules, s["minutes"].__round__(), s["level_start"]), {}).setdefault(s["policy"], []).append(s)
    if not groups:
        print("No finished runs yet. Runs you stopped early aren't compared.")
    for (tree, rules, minutes, level), by_policy in groups.items():
        print(f"\n{tree}: {minutes} minute runs from Woodcutting {level}. Tree settings: {rules}")
        for name, ss in by_policy.items():
            v = [s["normal_xp_per_hour"] for s in ss]
            spread = f", from {min(v):,} to {max(v):,}" if len(v) > 1 else ""
            print(f"  {name:<10} {len(v)} runs, average {statistics.mean(v):,.0f} XP/hour at the 1x rate{spread}")


def learn():
    from ironlive.learner import Learner
    from ironlive.policy import BRAIN
    from ironlive.school import exam, grade, teach
    new = BRAIN.with_name("newest.json")
    print("The AI starts knowing nothing and learns in the practice game. This takes under a minute.\n")
    scores = teach(new, seed=int(time.time()))
    print("\nBest version, in the practice game (XP an hour at the 1x rate):")
    for name, v in scores.items():
        print(f"  {name:<30} {v:>8,.0f}")
    if not BRAIN.exists() or grade(scores) > grade(exam(Learner.load(BRAIN))):
        new.replace(BRAIN)
        print("This is now the AI that plays.")
    else:
        print("It didn't beat the AI you already have, so that one still plays.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=("check", "play", "runs", "tree", "learn"))
    p.add_argument("tree", nargs="?", help="for 'tree': what to cut from now on; else just for this run")
    p.add_argument("--policy", default="nearest", choices=("nearest", "ai"))
    p.add_argument("--minutes", type=float, default=10)
    args = p.parse_args()
    if args.command == "runs":
        return runs()
    if args.command == "learn":
        return learn()
    try:
        if args.command == "tree":
            return choose_tree(args.tree)
        args.tree = args.tree or chosen_tree()
        parse_kinds(args.tree)
    except ValueError as e:
        raise SystemExit(str(e))
    if sys.platform != "win32":
        raise SystemExit("This plays the game on Windows only.")
    session(args, playing=args.command == "play")


if __name__ == "__main__":
    main()
