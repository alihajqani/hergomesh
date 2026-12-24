"""The shared city: its scenes, and the skills, tools and helpers that solve them.

A scene is stored as a card: a title, a tier and some obstacles, each with its solutions.
Whoever wrote the card, the code sets its size and its reward from the tier.
"""

import json

from hergomesh.game import seeds
from hergomesh.game.rules import clean_text

# tier: (obstacles, how many of them are hidden, reward in coins)
TIERS = {1: (2, 0, 180), 2: (2, 0, 320), 3: (3, 1, 600), 4: (5, 1, 1000), 5: (6, 2, 2400)}
COSTS = {1: 50, 2: 100, 3: 200, 4: 400, 5: 800}
TYPES = ("skill", "tool", "helper")
KINDS = ("theft", "sabotage", "attack", "other")
SKILL_NEED = 4  # the highest level a scene may ask for
# A big job has a visible obstacle that only a trained skill solves, at this level at least.
# A body starts at level 2 at most, so this takes days in the gym or a coach.
BIG_SKILL = {4: 3, 5: 4}
REPORT_LIMIT = 3
WIN_PAYS, WIN_PAYS_MOST = 10, 50  # percent more for each win in the same neighborhood, and the most
# No real weapons, drugs or explosives in the shop, whatever the model thinks of them.
_FORBIDDEN = ("تفنگ", "اسلحه", "هفتتیر", "مسلسل", "تیربار", "بمب", "نارنجک", "دینامیت", "باروت",
              "چاقو", "قمه", "خنجر", "موادمخدر", "تریاک", "هروئین", "کوکائین", "سیانور")


class Forbidden(ValueError):
    """A thing that this game does not have, such as a weapon."""


def key(text) -> str:
    """Names that differ only in spaces, half-spaces or marks are the same name."""
    return "".join(c for c in clean_text(text) if c.isalnum())


def _text(value, limit, what) -> str:
    text = clean_text(value, limit) if isinstance(value, str) else ""
    if not key(text):
        raise ValueError(f"{what} is empty")
    return text


# ---- things

def thing(store, thing_id):
    return store.one("SELECT * FROM things WHERE id=?", thing_id)


def find_thing(store, type_, name):
    return store.one("SELECT * FROM things WHERE type=? AND key=?", type_, key(name))


def is_skill(store, type_, name) -> bool:
    """The model sometimes calls a skill, such as picking locks, a tool."""
    return type_ != "skill" and find_thing(store, "skill", name) is not None


def check_thing(type_, name, cost=1) -> tuple:
    """The clean values of a new thing, or ValueError."""
    if type_ not in TYPES:
        raise ValueError("unknown type of thing")
    name = _text(name, 40, "name")
    if any(word in key(name) for word in _FORBIDDEN):
        raise Forbidden("not a thing for this game")
    return type_, name, cost if type(cost) is int and cost in COSTS else 2


def add_thing(store, type_, name, cost=1, strong=False, vehicle=False) -> int:
    """The id of this thing; a new one only if the city does not know the name yet."""
    type_, name, cost = check_thing(type_, name, cost)
    known = find_thing(store, type_, name)
    if known:
        return known["id"]
    if is_skill(store, type_, name):
        raise ValueError("a skill is not a tool or a helper")
    return store.run("INSERT INTO things(type, name, key, cost, strong, vehicle) VALUES(?,?,?,?,?,?)",
                     type_, name, key(name), cost, strong is True,
                     type_ == "tool" and vehicle is True).lastrowid


# ---- scenes

def check_draft(store, draft) -> dict:
    """Turn a proposed scene into a card that can be played, or raise ValueError.

    Nothing is stored until the whole draft has been checked.
    """
    if not isinstance(draft, dict):
        raise ValueError("a draft must be an object")
    tier, raw = draft.get("tier"), draft.get("obstacles")
    if type(tier) is not int or tier not in TIERS:
        raise ValueError("tier must be 1 to 5")
    if not isinstance(raw, list) or len(raw) < 2:
        raise ValueError("a scene needs two obstacles")
    while TIERS[tier][0] > len(raw):
        tier -= 1
    count, hidden, _ = TIERS[tier]
    card = {"title": _text(draft.get("title"), 60, "title"),
            "line": _text(draft.get("line"), 160, "line"),
            "kind": draft.get("kind") if draft.get("kind") in KINDS else "other"}
    who = draft.get("who")
    if isinstance(who, dict) and who.get("name") and who.get("role"):
        card["who"] = {"name": _text(who["name"], 30, "who"), "role": _text(who["role"], 40, "role")}
    obstacles = [_check_obstacle(o) for o in raw[:count]]
    gate = _gate(obstacles) if tier in BIG_SKILL else None
    if gate is not None:
        obstacles[gate]["hidden"] = False
        for solution in obstacles[gate]["solutions"]:
            solution["level"] = max(solution["level"], BIG_SKILL[tier])
    elif tier in BIG_SKILL:  # a big job that no training could help is a middle one
        tier = 3
        count, hidden, _ = TIERS[tier]
        obstacles = obstacles[:count]
    card["tier"] = tier
    # The wished hidden ones first, then from the end, until the tier has its number.
    order = sorted((i for i in range(count) if i != gate), key=lambda i: (not obstacles[i]["hidden"], -i))
    for place, i in enumerate(order):
        obstacles[i]["hidden"] = place < hidden
    with store.tx():
        for o in obstacles:
            o["solutions"] = [_store_solution(store, s) for s in o["solutions"]]
    card["obstacles"] = obstacles
    return card


def trained(obstacle) -> bool:
    """Only a skill solves this obstacle."""
    return all(solution["type"] == "skill" for solution in obstacle["solutions"])


def _gate(obstacles):
    """The place of the obstacle that only training solves, made so if needed; None if no
    obstacle names a skill. A way out is changed last, because tools help most there."""
    for index, obstacle in enumerate(obstacles):
        if trained(obstacle):
            return index
    for index, obstacle in sorted(enumerate(obstacles), key=lambda pair: pair[1]["getaway"]):
        skills = [s for s in obstacle["solutions"] if s["type"] == "skill"]
        if skills:
            obstacle["solutions"] = skills
            return index
    return None


def _check_obstacle(raw) -> dict:
    if not isinstance(raw, dict) or not isinstance(raw.get("solutions"), list):
        raise ValueError("an obstacle needs a name and solutions")
    solutions, seen = [], set()
    for s in raw["solutions"][:3]:
        if not isinstance(s, dict):
            raise ValueError("a solution must be an object")
        if s.get("type") == "secret":
            clean = {"type": "secret", "text": _text(s.get("text"), 120, "secret")}
            same = key(clean["text"])
        else:
            type_, name, cost = check_thing(s.get("type"), s.get("name"), s.get("cost"))
            level = s.get("level") if type(s.get("level")) is int else 1
            clean = {"type": type_, "name": name, "cost": cost, "strong": s.get("strong"),
                     "vehicle": s.get("vehicle"), "level": min(max(level, 1), SKILL_NEED)}
            same = type_, key(name)
        if same not in seen:
            seen.add(same)
            solutions.append(clean)
    if len(solutions) < 2:
        raise ValueError("an obstacle needs two solutions")
    return {"name": _text(raw.get("name"), 60, "obstacle"), "hidden": raw.get("hidden") is True,
            "getaway": raw.get("getaway") is True, "solutions": solutions}


def _store_solution(store, s) -> dict:
    if s["type"] == "secret":
        return s
    thing_id = add_thing(store, s["type"], s["name"], s["cost"], s["strong"], s["vehicle"])
    solution = {"type": s["type"], "id": thing_id}
    return solution | {"level": s["level"]} if s["type"] == "skill" else solution


def add_scene(store, card, player_id, now) -> int:
    return store.run(
        "INSERT INTO scenes(title, key, tier, card, player_id, created_at) VALUES(?,?,?,?,?,?)",
        card["title"], key(card["title"]), card["tier"], json.dumps(card, ensure_ascii=False),
        player_id, now).lastrowid


def scene(store, scene_id):
    return store.one("SELECT * FROM scenes WHERE id=?", scene_id)


def card(store, scene_id) -> dict:
    return json.loads(scene(store, scene_id)["card"])


def who(card) -> dict | None:
    """The character of a card, for a player or the model: only the name and the role."""
    return {name: card["who"][name] for name in ("name", "role")} if card.get("who") else None


def reward(card) -> int:
    """Coins for this card: more where others have won before, and none for freeing a friend."""
    if card.get("frees"):
        return 0
    return TIERS[card["tier"]][2] * (100 + min(WIN_PAYS_MOST, WIN_PAYS * card.get("wins", 0))) // 100


def _words(text) -> set:
    return {w for w in (key(part) for part in clean_text(text, 500).replace("\u200c", " ").split())
            if len(w) > 2}


def matching(store, text, limit=40) -> list:
    """Visible scenes, those that share words with the text first."""
    wanted = _words(text)
    rows = store.all("SELECT * FROM scenes WHERE hidden=0 ORDER BY id")

    def shared(row):
        own = _words(f"{row['title']} {json.loads(row['card'])['line']}")
        return sum(any(a in b or b in a for b in own) for a in wanted)
    return sorted(rows, key=shared, reverse=True)[:limit]


def as_draft(store, card) -> dict:
    """A card the way the model writes one, as an example."""
    def solution(s):
        if s["type"] == "secret":
            return s
        row = thing(store, s["id"])
        if s["type"] == "skill":
            return {"type": "skill", "name": row["name"], "level": s["level"]}
        return {"type": s["type"], "name": row["name"], "cost": row["cost"],
                "strong": bool(row["strong"]), "vehicle": bool(row["vehicle"])}
    return card | {"obstacles": [o | {"solutions": [solution(s) for s in o["solutions"]]}
                                 for o in card["obstacles"]]}


def names(store, text="", limit=60) -> dict:
    """Names of known things by type; those that share words with the text come first."""
    wanted = _words(text)
    result = {}
    for type_ in TYPES:
        rows = store.all("SELECT name FROM things WHERE type=? ORDER BY id", type_)
        rows.sort(key=lambda row: not any(a in b or b in a for a in wanted for b in _words(row["name"])))
        result[type_] = [row["name"] for row in rows[:limit]]
    return result


def hide_scene(store, scene_id) -> bool:
    return bool(store.run("UPDATE scenes SET hidden=1 WHERE id=? AND hidden=0", scene_id).rowcount)


def report_scene(store, scene_id, player_id) -> bool:
    """Count one report per player; True when this report hides the scene. The scenes that the
    city started with stay: a few accounts must not be able to empty it."""
    added = store.run("INSERT OR IGNORE INTO scene_reports(scene_id, player_id) VALUES(?,?)",
                      scene_id, player_id).rowcount
    count = store.one("SELECT COUNT(*) FROM scene_reports WHERE scene_id=?", scene_id)[0]
    made_by_player = scene(store, scene_id)["player_id"] is not None
    return bool(added) and made_by_player and count == REPORT_LIMIT and hide_scene(store, scene_id)


# ---- the start of the city

def _seed_solution(store, text) -> dict:
    type_, _, rest = text.partition(":")
    if type_ == "secret":
        return {"type": "secret", "text": rest}
    name, _, level = rest.partition(":")
    solution = {"type": type_, "id": find_thing(store, type_, name)["id"]}
    return solution | {"level": int(level)} if type_ == "skill" else solution


def ready_obstacle(store, name, solutions) -> dict:
    """An obstacle of `seeds` as a card holds it."""
    return {"name": name.lstrip("?!"), "hidden": "?" in name[:2], "getaway": "!" in name[:2],
            "solutions": [_seed_solution(store, s) for s in solutions]}


def seed(store):
    """Put the ready things and scenes into the city. A ready thing or scene that changed in
    `seeds` is brought up to date, also a thing that a player named first, so that the ready
    scenes keep their prices. A job that is already open keeps its own copy of the card."""
    with store.tx():
        for type_, name, *rest in seeds.THINGS:
            thing_id = add_thing(store, type_, name, *rest)
            cost, strong, vehicle = (*rest, *(1, False, False)[len(rest):])
            store.run("UPDATE things SET cost=?, strong=?, vehicle=? WHERE id=?",
                      cost, strong, vehicle, thing_id)
        for ready in seeds.SCENES:
            obstacles = [ready_obstacle(store, *raw) for raw in ready["obstacles"]]
            card = ready | {"obstacles": obstacles}
            row = store.one("SELECT id, card FROM scenes WHERE player_id IS NULL AND key=?", key(ready["title"]))
            if not row:
                add_scene(store, card, None, 0)
            elif json.loads(row["card"]) != card:
                store.run("UPDATE scenes SET card=?, tier=? WHERE id=?",
                          json.dumps(card, ensure_ascii=False), card["tier"], row["id"])
