"""Where a scene happens. Every neighborhood has its own bank, and remembers how it was robbed.

A neighborhood plays the scene of the city until somebody wins there; from then on it has a card
of its own in `places`. The way that was used is closed, a new weakness takes its place, and the
next job is harder and pays more. The code does all of this, so it works without a model.
An open job keeps its own copy of the card, so nobody loses work because of another winner.
"""

import json
import random

from hergomesh.game import seeds, world

RELAX = 7 * 86400  # so long without a win, and one added obstacle goes away again
ADDED = 2  # obstacles that a place can have on top of those of the scene
ADD_EVERY = 2  # wins


def card(store, scene_id, hood_id, now) -> dict:
    """The scene as it is in this neighborhood now."""
    row = store.one("SELECT * FROM places WHERE scene_id=? AND neighborhood_id=?", scene_id, hood_id)
    if not row:
        return world.card(store, scene_id)
    own = json.loads(row["card"])
    added = [o for o in own["obstacles"] if o.get("added")]
    quiet = max(0, int((now - row["won_at"]) // RELAX))
    gone = added[max(0, len(added) - quiet):]
    own["obstacles"] = [o for o in own["obstacles"] if o not in gone]
    return own


def way(index, obstacle, solution) -> dict | None:
    """What a player used for an obstacle, in a form that outlives the card of the job. A skill
    is no weakness of the place, so it is None."""
    if solution["type"] == "skill":
        return None
    used = {"text": solution["text"]} if solution["type"] == "secret" else {"id": solution["id"]}
    return {"obstacle": index, **({"name": obstacle["name"]} if obstacle.get("added") else {}), **used}


def harden(store, scene_id, hood_id, ways, now) -> dict | None:
    """Somebody won here with these ways: close them and say what changed. Every secret that was
    used stops working; without one, a tool or a helper does. None for a scene that stays."""
    own = card(store, scene_id, hood_id, now)
    if world.key(own["title"]) == world.key(seeds.OPENING[1]):
        return None  # the first minute promises every new player that the suit works there
    own["wins"] = own.get("wins", 0) + 1
    luck = random.Random(f"{scene_id}:{hood_id}:{own['wins']}")
    change = {"closed": [], "person": None, "old_person": None, "role": None, "added": None}
    for used in _to_close(own, ways):
        _close(store, own, used, change, luck)
    if own["wins"] % ADD_EVERY == 0:
        _add_obstacle(store, own, change, luck)
    store.run("INSERT OR REPLACE INTO places(scene_id, neighborhood_id, card, won_at, change)"
              " VALUES(?,?,?,?,?)", scene_id, hood_id, json.dumps(own, ensure_ascii=False), now,
              json.dumps(change, ensure_ascii=False))
    return change | {"hood": store.neighborhood(hood_id)["name"], "pay": world.reward(own)}


def changes(store, limit) -> list:
    """The places that changed last, for everybody to read."""
    return [{"title": card_["title"], "wins": card_["wins"], "hood": row["hood"], "won_at": row["won_at"],
             **json.loads(row["change"])}
            for row in store.all(
                "SELECT places.*, n.name AS hood FROM places JOIN scenes s ON s.id=scene_id"
                " JOIN neighborhoods n ON n.id=neighborhood_id WHERE s.hidden=0"
                " ORDER BY won_at DESC, scene_id LIMIT ?", limit)
            for card_ in [json.loads(row["card"])]]


def _find(own, used):
    """The obstacle that this way belongs to. The first ones keep their number for good; an added
    one is known by its name, because it can go and come back."""
    if "name" in used:
        return next((o for o in own["obstacles"] if o.get("added") and o["name"] == used["name"]), None)
    base = [o for o in own["obstacles"] if not o.get("added")]
    return base[used["obstacle"]] if used["obstacle"] < len(base) else None


def _solution(obstacle, used):
    """The place of a way among the solutions; None when somebody closed it before."""
    for place, solution in enumerate(obstacle["solutions"]):
        if solution["type"] == "secret":
            if "text" in used and world.key(solution["text"]) == world.key(used["text"]):
                return place
        elif solution["id"] == used.get("id"):
            return place
    return None


def _to_close(own, ways) -> list:
    ways = [used for used in ways if _find(own, used)]
    secrets = [used for used in ways if "text" in used]
    if secrets:
        return secrets

    def rank(used):
        """First a tool whose obstacle keeps another thing, last one that the scene does not list."""
        solutions = _find(own, used)["solutions"]
        others = [s for s in solutions if s["type"] != "secret" and s["id"] != used["id"]]
        return _solution(_find(own, used), used) is None, not others
    return sorted((used for used in ways if used["id"] not in _find(own, used).get("closed", ())), key=rank)[:1]


def _close(store, own, used, change, luck):
    obstacle = _find(own, used)
    place = _solution(obstacle, used)
    if place is None and "text" in used:
        return  # somebody with the same old card was first, or it was a way of that job alone
    if "id" in used:
        obstacle.setdefault("closed", []).append(used["id"])
    if place is not None:
        obstacle["solutions"][place] = {"type": "secret", "text": _new_secret(own, obstacle, used, luck)}
    change["closed"].append({
        "obstacle": obstacle["name"], "secret": "text" in used,
        "way": used["text"] if "text" in used else world.thing(store, used["id"])["name"]})
    who = own.get("who")
    if "text" in used and who and who.get("office") and who["name"] in used["text"]:
        _new_person(own, change, luck)


def _new_secret(own, obstacle, used, luck) -> str:
    """A weakness that this place does not have now and did not have just before, if there is one;
    in any case one that this obstacle does not have."""
    past = own.setdefault("past", [])
    past.append(used.get("text", ""))
    del past[:-len(seeds.NEW_SECRETS) // 3]
    def known(obstacles):
        return {s["text"] for o in obstacles for s in o["solutions"] if s["type"] == "secret"}

    here, everywhere = known([obstacle]), known(own["obstacles"])
    other = [text for text in seeds.NEW_SECRETS if text not in here]
    unknown = [text for text in other if text not in everywhere]
    return luck.choice([text for text in unknown if text not in past] or unknown or other)


def _new_person(own, change, luck):
    """Who was beaten by their own weakness loses the office; the next one has another name."""
    old = own["who"]["name"]
    new = luck.choice([name for name in seeds.NEW_PEOPLE if name != old])
    rename(own, new)
    change.update(old_person=old, person=new, role=own["who"]["role"])


def rename(own, new, keep=None):
    """Put somebody else in the place of the character of this card. `keep` is a secret about the
    new person: it takes the place of the one about the old person, or joins the obstacle that
    speaks of them, or else the first one that a secret can open."""
    old = own["who"]["name"]
    if keep:
        about = [(o, place) for o in own["obstacles"] for place, s in enumerate(o["solutions"])
                 if s["type"] == "secret" and old in s["text"]]
        if about:
            about[0][0]["solutions"][about[0][1]] = dict(keep)
        else:
            open_ones = [o for o in own["obstacles"] if not world.trained(o)]
            next((o for o in open_ones if old in o["name"]), open_ones[0])["solutions"].append(dict(keep))
    own["who"]["name"] = new
    own["line"] = own["line"].replace(old, new)
    for obstacle in own["obstacles"]:
        obstacle["name"] = obstacle["name"].replace(old, new)
        for solution in obstacle["solutions"]:
            if solution["type"] == "secret" and solution != keep:
                solution["text"] = solution["text"].replace(old, new)


def _add_obstacle(store, own, change, luck):
    if sum(bool(o.get("added")) for o in own["obstacles"]) >= ADDED:
        return
    names = {o["name"] for o in own["obstacles"]}
    closed = {thing for o in own["obstacles"] for thing in o.get("closed", ())}
    ready = [o for o in (world.ready_obstacle(store, *raw) for raw in seeds.NEW_OBSTACLES)
             if o["name"] not in names and not any(s.get("id") in closed for s in o["solutions"])]
    if ready:
        own["obstacles"].append(luck.choice(ready) | {"added": True})
        change["added"] = own["obstacles"][-1]["name"]
