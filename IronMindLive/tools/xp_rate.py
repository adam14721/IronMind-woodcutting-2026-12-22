"""Show or set the XP rate on the local RSMod server. 1 = the normal rate.

  python tools/xp_rate.py              show the rates
  python tools/xp_rate.py --set 1      set every account and new accounts (log out first)

The server reads an account's rate when it logs in. A copy of the save file is made first.
"""
import argparse
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ironlive.paths import server_folder  # noqa: E402


def show(con):
    for name, player, overall in con.execute(
            "select name, player_xp_rate_in_hundreds, global_xp_rate_in_hundreds from realms"):
        print(f"realm {name}: new accounts {player / 100:g}x, on top of everything {overall / 100:g}x")
    for number, rate in con.execute("select id, xp_rate_in_hundreds from characters"):
        print(f"account {number}: {rate / 100:g}x")


def set_rate(con, db, rate):
    copy = db.with_name(f"game.before-xp-rate-{time.strftime('%Y%m%d-%H%M%S')}.db")
    with sqlite3.connect(copy) as out:
        con.backup(out)
    out.close()
    with con:
        con.execute("update realms set player_xp_rate_in_hundreds = ? where name = 'dev'", (round(rate * 100),))
        con.execute("update characters set xp_rate_in_hundreds = ?", (round(rate * 100),))
    return copy


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--set", type=float, metavar="RATE")
    p.add_argument("--db", type=Path, help="the save file, if it isn't found by itself")
    args = p.parse_args()
    if args.db is None and server_folder():
        args.db = server_folder() / ".data/saves/game.db"
    if args.db is None or not args.db.is_file():
        raise SystemExit("Can't find the server's save file (.data\\saves\\game.db). Give it with --db.")
    con = sqlite3.connect(args.db, timeout=10)
    if args.set is not None:
        if not 0 < args.set <= 1000:
            raise SystemExit("The rate must be above 0 and at most 1000.")
        import psutil
        if any(c.status == psutil.CONN_ESTABLISHED and c.raddr and c.raddr.port == 43594
               for c in psutil.net_connections(kind="tcp")):
            raise SystemExit("Log out first: the server saves the old rate over this one when you log out.")
        print(f"Saved a copy of the old file as {set_rate(con, args.db, args.set).name}")
    show(con)
    con.close()


if __name__ == "__main__":
    main()
