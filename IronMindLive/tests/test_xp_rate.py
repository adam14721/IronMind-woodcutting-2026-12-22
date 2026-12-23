import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import xp_rate  # noqa: E402


def test_sets_every_account_and_keeps_a_copy(tmp_path):
    db = tmp_path / "game.db"
    con = sqlite3.connect(db)
    con.executescript("""
        create table realms (name, player_xp_rate_in_hundreds, global_xp_rate_in_hundreds);
        create table characters (id, xp_rate_in_hundreds);
        insert into realms values ('dev', 15000, 100), ('other', 300, 100);
        insert into characters values (1, 15000), (2, 100);""")
    copy = xp_rate.set_rate(con, db, 1)
    assert con.execute("select * from realms").fetchall() == [("dev", 100, 100), ("other", 300, 100)]
    assert con.execute("select * from characters").fetchall() == [(1, 100), (2, 100)]
    assert sqlite3.connect(copy).execute("select * from characters").fetchall() == [(1, 15000), (2, 100)]
