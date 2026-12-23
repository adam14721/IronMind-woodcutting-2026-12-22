"""IronMind Live. LOCAL RSMOD SERVER ONLY.

  python play.py check                     safety checks, find the game view, list the trees. No clicks.
  python play.py play [--policy nearest] [--minutes 10]
  python play.py runs                      compare the runs so far

Stop it with F8, by moving the mouse, or by clicking another window.
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

from ironlive.paths import server_folder

HERE = Path(__file__).resolve().parent
RUNS = HERE / "runs"
SAFETY_EVERY = 3    # seconds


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


def to_front(hwnd):
    import ctypes
    ctypes.windll.user32.SetForegroundWindow(hwnd)
    time.sleep(0.5)


def session(args, playing):
    import ctypes
    from ironlive import safety, world
    from ironlive.feed import FeedLost
    from ironlive.hands import Hands, Stop
    from ironlive.policy import POLICIES
    from ironlive.runner import GiveUp, Runner
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except OSError:
        pass    # already set
    try:
        hwnd, feed = connect()
        print("Local-only checks passed: the client is on your RSMod server and no live game is connected.")
        to_front(hwnd)
        state = feed.next_state(None, timeout=5)
        if state.get("world") != 1 or state.get("feed") != 2:
            raise GiveUp("this client has the old Skill Recorder; start it with 'Start RSProx.cmd'")
        w = world.parse(state)
        hands = Hands(hwnd, feed)
        origin, scale = hands.calibrate(w)
    except (safety.NotLocal, FeedLost, GiveUp, Stop) as e:
        raise SystemExit(f"Not starting: {e}")
    print(f"Game view found at {origin[0]:.0f}, {origin[1]:.0f} (scale {scale[0]:.2f} x {scale[1]:.2f}).")
    print(f"Woodcutting {w.level}, {w.free} free slots. Trees in range:")
    for t in w.trees:
        note = "" if t.box else " (off screen)"
        note += "" if world.LEVELS[t.kind] <= w.level else " (level too low)"
        print(f"  {t.kind:<9} {t.dist:>2} tiles away{note}")
    if not playing:
        return

    RUNS.mkdir(exist_ok=True)
    stem = RUNS / f"{time.strftime('%Y-%m-%d_%H-%M-%S')}_{args.policy}"
    last = [time.monotonic()]

    def guard():
        if time.monotonic() - last[0] > SAFETY_EVERY:
            safety.full_check(hwnd)
            last[0] = time.monotonic()

    print(f"\nPlaying '{args.policy}' for {args.minutes:g} minutes. Stop: F8, move the mouse, or click another window.")
    why = "finished"
    with open(f"{stem}.jsonl", "w", encoding="utf-8") as out:
        run = Runner(feed, hands, POLICIES[args.policy](), out, safety_check=guard)
        try:
            run.run(round(args.minutes * 100))      # 100 game ticks a minute
        except (Stop, GiveUp, FeedLost, safety.NotLocal, KeyboardInterrupt) as e:
            why = str(e) or "Ctrl+C"
    if run.first is None:
        raise SystemExit(f"Stopped before it began: {why}")
    score = dict(ended=why, full_run=why == "finished", tree_settings=tree_settings(), **run.score())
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
            groups.setdefault((rules, s["minutes"].__round__(), s["level_start"]), {}).setdefault(s["policy"], []).append(s)
    if not groups:
        print("No finished runs yet. Runs you stopped early aren't compared.")
    for (rules, minutes, level), by_policy in groups.items():
        print(f"\n{minutes} minute runs from Woodcutting {level}. Tree settings: {rules}")
        for name, ss in by_policy.items():
            v = [s["normal_xp_per_hour"] for s in ss]
            spread = f", from {min(v):,} to {max(v):,}" if len(v) > 1 else ""
            print(f"  {name:<10} {len(v)} runs, average {statistics.mean(v):,.0f} XP/hour at the 1x rate{spread}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=("check", "play", "runs"))
    p.add_argument("--policy", default="nearest", choices=("nearest",))
    p.add_argument("--minutes", type=float, default=10)
    args = p.parse_args()
    if args.command == "runs":
        return runs()
    if sys.platform != "win32":
        raise SystemExit("This plays the game on Windows only.")
    session(args, playing=args.command == "play")


if __name__ == "__main__":
    main()
