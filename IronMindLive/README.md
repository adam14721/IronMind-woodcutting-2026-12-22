# IronMind Live

IronMind playing Woodcutting on your **local RSMod server only**. It checks for the local server
before it starts and every few seconds after that, and stops if a live game world is connected
anywhere on the PC (`ironlive/safety.py`). It doesn't try to look human.

## Use it
1. Start the RSMod server. Close RSProx and its RuneLite.
2. Run `Start RSProx.cmd`, launch RuneLite from RSProx and log in. In the plugin list,
   **Skill Recorder** must be on with **Live feed** ticked. **Recording** isn't needed.
3. Load your "ai start" stats from the potato. Stand near a few trees with an axe and the
   inventory tab open. For the nearest-tree runs, have no NPCs attacking. Zoom out so the trees are on screen.
4. `1 Check.cmd` finds the game view and lists the trees. It moves the mouse but clicks nothing.
5. `2 Nearest tree - 2 minute test.cmd`, then `3 ... 10 minute run.cmd` for a score that counts.

## The learning AI (tick manipulation)
Nobody told it how tick manipulation works. It practises in a copy of your server's chopping and
fighting rules (`ironlive/practice.py`), and finds out by itself what earns the most logs.
`5 Watch the AI learn.cmd` shows it start from nothing; that needs no game.
It has practised mostly with the potato's tree settings on normal (a teak lasts about 30 seconds of
chopping), and some with trees that fall after a set number of logs.

To let it play your real server:
1. Stand between the two teaks. Wield the magic shortbow on **Rapid**, with no arrows, and carry
   your axe. Turn **Auto Retaliate** on.
2. Get 2 birds on you with the potato, hitting on alternate ticks.
3. `1 Check.cmd` watches for 8 seconds and says what's missing, if anything.
4. `6 AI - 2 minute test.cmd`, then `7 AI - 10 minute run.cmd`.

It uses only the teaks you can reach without moving. It stops if your health drops to a quarter,
if you're moved off your tile, or after 100 ticks without a log.

Stop with **F8**, by moving the mouse, or by clicking another window.
Dropping needs "Shift click to drop items" on in the game settings, or Drop as the left-click.

## Which tree
It cuts teak only. `Choose tree.cmd` changes that, for example to `mahogany`, `teak, mahogany` or
`any`. The choice is kept in `settings.json`. Runs are only compared with runs on the same trees.

## Fair runs
Load "ai start" before every run, start on the same tile, and keep the potato's tree settings
the same. `4 Compare runs.cmd` only groups runs with the same length, level and tree settings.
Set the account to 1x XP first, or the level climbs during a run: log out, run
`0 Set XP rate to 1x.cmd`, then log back in. It copies the server's save file first.

## What's here
| Path | What it does |
|---|---|
| `ironlive/feed.py` | reads the live feed |
| `ironlive/world.py` | turns a tick into trees, logs, level and XP |
| `ironlive/hands.py` | moves, checks what the game says a click would do, then clicks |
| `ironlive/console.py` | keeps the black window from covering the game |
| `ironlive/paths.py` | finds the RSMod folder |
| `ironlive/runner.py` | asks the policy for a decision and records what came of it |
| `ironlive/policy.py` | the players: "nearest" is the score to beat, "ai" is the learning one |
| `ironlive/practice.py` | the practice game: your server's chopping and fighting rules |
| `ironlive/learner.py` | what the AI sees, what it can do, and how it learns |
| `ironlive/school.py` | teaches it in the practice game and tests it |
| `ironlive/tick_runner.py` | plays the real game with it, one decision every tick |
| `brain/teak.json` | what it has learned |
| `recorder/` | the Skill Recorder with position, XP, health, weapon and all nearby trees added to its feed |
| `runs/` | one `.jsonl` of decisions and one `.score.json` per run |
| `tests/` | tests against a pretend game: `python -m pytest tests` (needs `pip install pytest`) |

`recorder/dist/skill-recorder-3.jar` is built from `recorder/src` against RuneLite 1.11.19.
Your original Skill Recorder is unchanged; use its own shortcut to go back to it.
