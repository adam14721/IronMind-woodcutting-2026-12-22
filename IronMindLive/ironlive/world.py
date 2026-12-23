"""What the game looks like on one tick, in the form the players (policies) use."""
from dataclasses import dataclass

# Log item id -> (tree, Woodcutting level, XP per log at the normal 1x rate)
LOGS = {
    1511: ("normal", 1, 25.0),
    1521: ("oak", 15, 37.5),
    1519: ("willow", 30, 67.5),
    6333: ("teak", 35, 85.0),
    1517: ("maple", 45, 100.0),
    6332: ("mahogany", 50, 125.0),
    1515: ("yew", 60, 175.0),
    1513: ("magic", 75, 250.0),
    19669: ("redwood", 90, 380.0),
}
LEVELS = {name: level for name, level, _ in LOGS.values()}


ANY = "any"


def parse_kinds(text):
    """"teak" or "teak, mahogany" -> the tree kinds to cut. "any" means every kind."""
    kinds = [k.strip().lower() for k in text.split(",") if k.strip()]
    wrong = [k for k in kinds if k != ANY and k not in LEVELS]
    if not kinds or wrong:
        raise ValueError(f"{', '.join(wrong) or 'Nothing'} isn't a tree I know. Use {ANY}, {', '.join(LEVELS)}.")
    return tuple(LEVELS) if ANY in kinds else tuple(k for k in LEVELS if k in kinds)


def kind_of(name):
    """"Oak tree" -> "oak". A plain "Tree", "Dead tree" and so on give normal logs."""
    n = name.lower()
    for kind in LEVELS:
        if kind in n:
            return kind
    return "normal"


@dataclass(frozen=True)
class Tree:
    key: tuple      # south-west tile, which also identifies a click on it
    id: int
    kind: str
    dist: int       # tiles between you and its nearest edge
    box: tuple      # x, y, w, h on the game canvas, or None when off screen
    reach: bool = False     # can you chop it from where you stand?


@dataclass(frozen=True)
class World:
    tick: int
    x: int
    y: int
    plane: int
    anim: int
    moving: bool
    xp: int
    level: int
    logs: dict      # log item id -> how many
    log_slots: tuple    # (slot, x, y) centre of each inventory slot holding a log
    free: int
    slots_visible: bool
    trees: tuple    # standing trees you can chop down
    canvas: tuple   # width, height
    canvas_screen: tuple    # where the feed says the canvas is on screen, or None
    my_tile: tuple = None   # box around the tile you stand on
    hp: int = None
    hp_max: int = None
    weapon: int = None      # item id, -1 for none
    style: int = None       # which attack style button is on, 0 first
    retaliate: bool = None

    @property
    def full(self):
        return self.free == 0

    @property
    def log_count(self):
        return sum(self.logs.values())

    def tree(self, key):
        return next((t for t in self.trees if t.key == key), None)


def _gap(a, lo, size):
    return max(lo - a, 0, a - (lo + size - 1))


def parse(s):
    trees = []
    for o in s.get("trees", ()):
        if o["class"] != "tree" or not any(a.lower().startswith("chop") for a in o["acts"]):
            continue
        gaps = _gap(s["x"], o["sx"], o["w"]), _gap(s["y"], o["sy"], o["h"])
        box = tuple(o["box"]) if o.get("box") else None
        trees.append(Tree((o["sx"], o["sy"]), o["id"], kind_of(o["name"]), max(gaps), box, sum(gaps) == 1))
    trees.sort(key=lambda t: (t.dist, t.key))
    logs = {}
    for _, item, qty in s["inv"]:
        if item in LOGS:
            logs[item] = logs.get(item, 0) + qty
    labels = s.get("labels", {})
    slots = labels.get("inventory_slots", ())
    centre = lambda b: (int(b[0] + b[2] / 2), int(b[1] + b[3] / 2))  # noqa: E731
    sx, sy = s.get("canvas_sx"), s.get("canvas_sy")
    return World(
        tick=s["tick"], x=s["x"], y=s["y"], plane=s["p"], anim=s["anim"], moving=bool(s["moving"]),
        xp=s["wc_xp"], level=s["wc_lvl"], logs=logs,
        log_slots=tuple((i["slot"], *centre(i["box"])) for i in slots if i["item"] in LOGS),
        free=28 - len(s["inv"]), slots_visible=bool(slots), trees=tuple(trees),
        canvas=(labels.get("canvas_w", 765), labels.get("canvas_h", 503)),
        canvas_screen=None if sx is None or sy is None else (sx, sy),
        my_tile=tuple(labels["my_tile"]) if labels.get("my_tile") else None,
        **{k: s.get(k) for k in ("hp", "hp_max", "weapon", "style", "retaliate")},
    )
