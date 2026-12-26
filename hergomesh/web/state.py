"""What the page shows besides the talk: the player, the open job, the people and the city.

Only what this player may know: no Telegram ids, no secrets, and no obstacle that was not found.
"""

import json
import random

from hergomesh import paper
from hergomesh.bot import texts
from hergomesh.game import body, daily, fights, missions, officer, offices, opening, operations, places, watch, whodunit, world
from hergomesh.game.rules import ENERGY_MAX
from hergomesh.store import CENTER_ID
from hergomesh.web import looks
from hergomesh.web.stage import plain_buttons

DAY = 86400
NEWS = 30
PEOPLE = 60
HOODS = 40
CHANGES = 3  # places that changed last
FACES = 5  # people that a neighborhood shows


def picture(app, player) -> dict:
    store, now = app.store, app.clock()
    player = store.player(player["id"])
    waiting = opening.begin(store, player["id"])  # the story of a new player waits for an answer
    job = operations.current(store, player["id"], now)
    return {
        "me": _me(store, player, now),
        "missions": [dict(row) for row in missions.status(store, player["id"], now)],
        "daily": _daily(app, player, now),
        "paper": _paper(store, now),
        "asked": app._asked.get(player["tg_id"]),
        "job": _job(app, job, now) if job else None,
        "offers": [] if job else _offers(app, player, now),
        "offices": [{"id": scene_id, "role": role, "holder": held and held["nickname"],
                     "mine": bool(held) and held["player_id"] == player["id"],
                     "left": round(held["until"] - now) if held else None}
                    for scene_id, _, role, held in offices.listed(store, player["neighborhood_id"], now)],
        "alarm": _alarm(store, player, now),
        "fight": _fight(store, player, now),
        "pursuit": _pursuit(store, player, now),
        "strike": _strike(store, player, now),
        "events": _events(app, player, now),
        "news": _news(store, now),
        "changes": [{name: change[name] for name in ("title", "hood", "wins", "closed", "person", "old_person",
                                                     "role", "added")} | {"ago": max(0, round(now - change["won_at"]))}
                    for change in places.changes(store, CHANGES)],
        "hoods": _hoods(store, player, now),
        "people": _people(store, player, now),
        "bot": app.bot_username,
        "opening": waiting,
        "intro": waiting and opening.untouched(store, player["id"]),  # the page shows the story as eight frames
    }


def _me(store, player, now):
    return {
        "name": player["nickname"], "coins": player["coins"],
        "energy": store.energy(player["id"], now), "energy_max": ENERGY_MAX,
        "hood": store.neighborhood(player["neighborhood_id"])["name"],
        "jail": max(0, round(player["jail_until"] - now)),
        "hospital": max(0, round(player["hospital_until"] - now)),
        "skills": [{"name": row["name"], "level": row["level"]} for row in body.skills(store, player["id"])],
        "skill_max": body.TOP_LEVEL,
        "tools": [row["name"] for row in body.tools(store, player["id"])],
        "weakness": body.weakness(store, player["id"]),
        "watch": _watch(store, player["id"]),
        "theme": looks.theme(store, player["id"]),
        "fresh": opening.fresh(store, player["id"]),
        "officer": _officer(store, player["id"], now),
    }


def _officer(store, player_id, now):
    """Who runs after this player, once they have met."""
    about = officer.about(store, player_id, now)
    return about | {"mood": texts.MOODS[about["heat"]]} if about["met"] else None


def _daily(app, player, now):
    """How far this player is with the plan of the day. The page plays it in the talk."""
    day = daily.today(now)
    found = daily.board(app.store, player["id"], day)
    tried, solved = daily.crowd(app.store, day)
    return {"number": found.case.number, "title": found.case.title, "line": found.case.line,
            "grid": [one["marks"] for one in found.tries], "left": daily.TRIES - len(found.tries),
            "pay": None if found.over else daily.COINS[len(found.tries)], "over": found.over, "solved": found.solved,
            "coins": found.coins, "tried": tried, "winners": solved,
            "streak": daily.streak(app.store, player["id"], day), "ends": round((day + 1) * DAY - now),
            "share": app._share_url(player["id"], found).removeprefix("https://t.me") if found.over else None}


def _paper(store, now):
    row = paper.last(store)
    return row and {"number": row["number"], "ago": max(0, round(now - row["made_at"])),
                    "head": paper.stories(store, row)[:240]}


def _alarm(store, player, now):
    """The robbery that this player can still stop."""
    raid = offices.alarm(store, player["id"], now)
    if not raid:
        return None
    card = json.loads(store.one("SELECT data FROM jobs WHERE id=?", raid["job_id"])["data"])["card"]
    return {"job": raid["job_id"], "title": card["title"], "left": round(raid["ends_at"] - now),
            "obstacles": [{"name": o["name"], "fits": offices.fits(store, player["id"], o)} for o in card["obstacles"]]}


def _fight(store, player, now):
    """The attack that this player can still answer."""
    fight = fights.alarm(store, player["id"], now)
    if not fight:
        return None
    kind = fight["kind"]
    return {"id": fight["id"], "name": store.player(fight["attacker_id"])["nickname"], "coming": texts.COMING[kind],
            "left": round(fight["ends_at"] - now),
            "ways": [{"way": way, "text": label.split(maxsplit=1)[1],
                      "points": fights.defence(store, player["id"], kind, way).total}
                     for way, label in texts.FACES[kind].items()]}


def _pursuit(store, player, now):
    """Who this player can still run after."""
    fight = fights.pursuit(store, player["id"], now)
    return fight and {"id": fight["id"], "name": fight["nickname"], "coins": fight["delta"],
                      "left": round(fight["ends_at"] - now)}


def _strike(store, player, now):
    """The own attack that waits for an answer."""
    fight = fights.strike(store, player["id"])
    return fight and {"name": store.player(fight["target_id"])["nickname"], "left": max(0, round(fight["ends_at"] - now))}


def _watch(store, player_id):
    picked = watch.tools(store, player_id)
    return {"quiet": watch.quiet(store, player_id), "tools": [
        {"id": row["id"], "name": row["name"], "on": row["id"] in picked} for row in body.tools(store, player_id)]}


def _scene(card):
    return {"title": card["title"], "line": card["line"], "tier": card["tier"], "kind": card["kind"],
            "reward": world.reward(card), "wins": card.get("wins", 0),
            "closed": bool(card.get("past"))}


def _job(app, job, now):
    store, crew = app.store, app._crew_look_rows(job.player_id)
    raid = offices.raid(store, job.id)
    have, claims = operations.have(store, job), operations.listed(store, job)
    obstacles = [{"name": job.card["obstacles"][index]["name"],
                  "closed": [world.thing(store, thing_id)["name"]
                             for thing_id in job.card["obstacles"][index].get("closed", ())],
                  "way": operations.called(have[claims[index]]) if index in claims else None}
                 for index in job.seen]
    return {**_scene(job.card), "who": world.who(job.card), "state": job.state, "scene": job.scene_id,
            "left": max(0, round(job.ends_at - now)) if job.state == "chase" else None,
            "hood": store.neighborhood(job.hood or store.player(job.player_id)["neighborhood_id"])["name"],
            "raid": {"left": max(0, round(raid["ends_at"] - now))} if raid else None,
            "frees": (job.card.get("frees") or {}).get("name"),
            "movable": operations.movable(job) and not raid,
            "crew": {"tap": crew[0][0].data, "text": crew[0][0].text} if crew else None,
            "obstacles": obstacles, "more": len(job.seen) < len(job.card["obstacles"]),
            "secrets": [have[ref]["name"] for ref in job.found]}


def _offers(app, player, now):
    """The same three scenes all day, until the player plays one."""
    played = app.store.one("SELECT COUNT(*) FROM jobs WHERE player_id=?", player["id"])[0]
    luck = random.Random(f"{player['id']}:{now // DAY}:{played}")
    return [{"id": scene_id, **_scene(card)} for scene_id, card in app._offered_scenes(player["id"], luck)]


def _events(app, player, now):
    """The open courts, heists and races where this player can do something."""
    store, shown = app.store, []
    cases = whodunit.visible(store, player, now)  # also of another neighborhood, for a suspect
    for event in store.all("SELECT * FROM events WHERE state!='done' AND ends_at>?"
                           " AND (neighborhood_id=? OR neighborhood_id IS NULL OR id IN (SELECT value FROM json_each(?)))"
                           " ORDER BY id DESC", now, player["neighborhood_id"], json.dumps(cases)):
        member = store.one("SELECT 1 FROM event_members WHERE event_id=? AND player_id=?",
                           event["id"], player["id"])
        voted = store.one("SELECT 1 FROM votes WHERE event_id=? AND voter_id=?", event["id"], player["id"])
        if event["state"] == "choice" and not member:
            continue
        text, buttons = app._view(event["id"])
        rows = [[button for button in row if not (voted and button["data"].startswith(("vote:", "accuse:")))]
                for row in plain_buttons(buttons)]
        shown.append({"id": event["id"], "kind": event["kind"], "text": text, "voted": bool(voted),
                      "left": round(event["ends_at"] - now), "buttons": [row for row in rows if row]})
    return shown


def _news(store, now):
    rows = store.all(
        "SELECT a.*, p.nickname, n.name AS hood FROM actions a JOIN players p ON p.id=a.player_id"
        " JOIN neighborhoods n ON n.id=p.neighborhood_id"
        " WHERE a.hidden=0 AND p.banned=0 ORDER BY a.id DESC LIMIT ?", NEWS)
    masked = whodunit.masked(store)

    def told(row):
        if row["id"] in masked:  # nobody knows who did it
            title, hood = masked[row["id"]]
            return {"who": None, "hood": hood, "story": texts.masked_story(title)}
        return {"who": None if row["kind"] == "heist" else row["nickname"], "hood": row["hood"], "story": row["story"]}
    return [{"id": row["id"], **told(row), "kind": row["kind"], "ok": bool(row["success"]), "coins": row["delta"],
             "ago": max(0, round(now - row["created_at"]))} for row in rows]


def _hoods(store, player, now):
    result = []
    for hood in store.all(
            "SELECT n.id, n.name, COUNT(p.id) AS people, COALESCE(SUM(p.coins), 0) AS coins"
            " FROM neighborhoods n LEFT JOIN players p ON p.neighborhood_id=n.id AND p.banned=0"
            " GROUP BY n.id ORDER BY n.id=? DESC, people DESC, n.id LIMIT ?",
            player["neighborhood_id"], HOODS):
        faces = store.all("SELECT nickname FROM players WHERE neighborhood_id=? AND banned=0"
                          " ORDER BY coins DESC, id LIMIT ?", hood["id"], FACES)
        today = store.one("SELECT COUNT(*) FROM actions a JOIN players p ON p.id=a.player_id"
                          " WHERE p.neighborhood_id=? AND a.hidden=0 AND a.created_at>?",
                          hood["id"], now - DAY)[0]
        result.append({"name": hood["name"], "people": hood["people"], "coins": hood["coins"],
                       "today": today, "faces": [row["nickname"] for row in faces],
                       "mine": hood["id"] == player["neighborhood_id"], "center": hood["id"] == CENTER_ID})
    return result


def _people(store, player, now):
    def place(row):
        for name, until in (("jail", "jail_until"), ("hospital", "hospital_until"), ("safe", "protected_until")):
            if row[until] > now:
                return name
        return None
    return [{"id": row["id"], "name": row["nickname"], "hood": row["hood"], "coins": row["coins"],
             "place": place(row)} for row in store.all(
        "SELECT p.*, n.name AS hood FROM players p JOIN neighborhoods n ON n.id=p.neighborhood_id"
        " WHERE p.banned=0 AND p.id!=? ORDER BY p.neighborhood_id=? DESC, p.coins DESC, p.id LIMIT ?",
        player["id"], player["neighborhood_id"], PEOPLE)]
