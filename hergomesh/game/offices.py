"""Players who hold an office of their neighborhood, such as the bank manager.

The holder stands in the scene in place of the ready character, with their own weakness. When
somebody robs the place, the holder hears of it and can put a guard on one obstacle; the dice wait
for that in `raids`, so a restart does not lose it. None of this needs a model.
"""

import json

from hergomesh.game import body, places, world
from hergomesh.game.errors import Refused, check_free

DAY = 86400
PRICE, PAY, TERM = 500, 100, 7 * DAY
STOPPED = 100  # coins for stopping a robbery, once a day
GUARD_SECONDS = 600
GUARDED, FITTING = 10, 20  # percent off the chance: any guard, and one with a thing that fits
NOBODY = -1  # the holder lets it go


# ---- who holds what

def holder(store, scene_id, hood_id, now):
    """The office of this place, when a player holds it."""
    return store.one("SELECT o.*, p.nickname, p.tg_id FROM offices o JOIN players p ON p.id=player_id"
                     " WHERE scene_id=? AND o.neighborhood_id=? AND until>? AND p.banned=0", scene_id, hood_id, now)


def mine(store, player_id, now):
    return store.one("SELECT * FROM offices WHERE player_id=? AND until>?", player_id, now)


def role(store, scene_id) -> str | None:
    """The name of the office in this scene, or None."""
    row = world.scene(store, scene_id)
    who = json.loads(row["card"]).get("who") if row and not row["hidden"] else None
    return who["role"] if who and who.get("office") else None


def listed(store, hood_id, now) -> list:
    """The offices of a neighborhood: (scene id, title, role, the holder or None)."""
    rows = store.all("SELECT id, title FROM scenes WHERE hidden=0 AND json_extract(card, '$.who.office')=1"
                     " ORDER BY tier, id")
    return [(row["id"], row["title"], role(store, row["id"]), holder(store, row["id"], hood_id, now)) for row in rows]


def take(store, player_id, scene_id, now) -> str:
    """Pay for an office in one's own neighborhood; returns its name."""
    player = store.player(player_id)
    check_free(player, now)
    name = role(store, scene_id)
    if not name:
        raise Refused("no_office")
    if mine(store, player_id, now):
        raise Refused("office_have")
    if holder(store, scene_id, player["neighborhood_id"], now):
        raise Refused("office_taken")
    if store.one("SELECT 1 FROM jobs WHERE player_id=? AND scene_id=? AND state IN ('open', 'chase')",
                 player_id, scene_id):
        raise Refused("office_job")
    with store.tx():
        body.spend_coins(store, player_id, PRICE)
        store.run("DELETE FROM offices WHERE player_id=?", player_id)  # one whose time is over
        store.run("INSERT OR REPLACE INTO offices(scene_id, neighborhood_id, player_id, since, until)"
                  " VALUES(?,?,?,?,?)", scene_id, player["neighborhood_id"], player_id, now, now + TERM)
    return name


def payday(store, now) -> list:
    """Pay the days that have passed, and close the offices whose time is over; returns those."""
    ended = []
    with store.tx():
        for row in store.all("SELECT o.*, p.tg_id, p.dm FROM offices o JOIN players p ON p.id=player_id"):
            days = int((min(now, row["until"]) - row["since"]) // DAY)
            if days > row["paid"]:
                store.run("UPDATE players SET coins=coins+? WHERE id=?", (days - row["paid"]) * PAY, row["player_id"])
                store.run("UPDATE offices SET paid=? WHERE player_id=?", days, row["player_id"])
            if row["until"] <= now:
                store.run("DELETE FROM offices WHERE player_id=?", row["player_id"])
                ended.append(row)
    return ended


# ---- the holder in the scene

def card(store, scene_id, hood_id, now) -> dict:
    """The scene in this neighborhood, with the player who holds the office there."""
    own, held = places.card(store, scene_id, hood_id, now), holder(store, scene_id, hood_id, now)
    if not held:
        return own
    was, name = own["who"]["name"], held["nickname"]
    weak = {"type": "secret", "text": f"{name} {body.weakness(store, held['player_id'])}"}
    places.rename(own, name, keep=weak)
    own["who"]["was"] = was
    return own


def robbed(store, scene_id, hood_id, robber_id, ways, now) -> dict | None:
    """The place was robbed: the holder loses the office, and a weakness that was used."""
    held = holder(store, scene_id, hood_id, now)
    if not held or held["player_id"] == robber_id:
        return None
    store.run("DELETE FROM offices WHERE player_id=?", held["player_id"])
    if any(body.weakness(store, held["player_id"]) in used.get("text", "") for used in ways):
        body.new_weakness(store, held["player_id"])
    return {"player_id": held["player_id"], "name": held["nickname"], "role": role(store, scene_id) or "",
            "hood": hood_id}


# ---- the alarm

def watcher(store, job, hood_id, now):
    """The holder who can answer now, or None."""
    held = holder(store, job.scene_id, hood_id, now)
    if not held or held["player_id"] == job.player_id:
        return None
    player = store.player(held["player_id"])
    free = player["dm"] and player["jail_until"] <= now and player["hospital_until"] <= now
    return held if free else None


def raid(store, job_id):
    return store.one("SELECT * FROM raids WHERE job_id=?", job_id)


def begin_raid(store, job, held, plan, now):
    """Keep the plan until the holder has answered. Who calls this has taken the energy."""
    store.run("INSERT INTO raids(job_id, player_id, holder_id, ends_at, state, data) VALUES(?,?,?,?,'wait',?)",
              job.id, job.player_id, held["player_id"], now + GUARD_SECONDS, json.dumps(plan, ensure_ascii=False))


def alarm(store, holder_id, now):
    """The robbery that this holder can still stop."""
    return store.one("SELECT * FROM raids WHERE holder_id=? AND state='wait' AND ends_at>? ORDER BY ends_at",
                     holder_id, now)


def fits(store, player_id, obstacle) -> bool:
    """Whether the holder has something that belongs to this obstacle, so they know the trick."""
    tools = {row["id"] for row in body.tools(store, player_id)}
    return any(s["type"] == "tool" and s["id"] in tools
               or s["type"] == "skill" and body.level(store, player_id, s["id"]) >= s["level"]
               for s in obstacle["solutions"])


def guard(store, job_id, holder_id, index, now) -> int:
    """The answer of the holder, once; returns the percent that it takes off."""
    row = raid(store, job_id)
    if not row or (row["holder_id"], row["state"]) != (holder_id, "wait") or row["ends_at"] <= now:
        raise Refused("guard_late")
    obstacles = json.loads(store.one("SELECT data FROM jobs WHERE id=?", job_id)["data"])["card"]["obstacles"]
    if index != NOBODY and not 0 <= index < len(obstacles):
        raise Refused("guard_late")
    off = 0 if index == NOBODY else FITTING if fits(store, holder_id, obstacles[index]) else GUARDED
    store.run("UPDATE raids SET state='ready', guard=? WHERE job_id=?", off, job_id)
    return off


def let_go(store, job_id):
    """Nobody will answer: the dice can fall."""
    store.run("UPDATE raids SET state='ready' WHERE job_id=? AND state='wait'", job_id)


def due(store, now) -> list:
    return [row["job_id"] for row in store.all(
        "SELECT job_id FROM raids WHERE state='ready' OR state='wait' AND ends_at<=? ORDER BY ends_at", now)]


def claim(store, job_id, now):
    """The raid whose dice fall now, for the first who asks; None for the others."""
    taken = store.run("UPDATE raids SET state='rolling' WHERE job_id=?"
                      " AND (state='ready' OR state='wait' AND ends_at<=?)", job_id, now).rowcount
    return raid(store, job_id) if taken else None


def later(store, job_id):
    store.run("UPDATE raids SET state='ready' WHERE job_id=? AND state='rolling'", job_id)


def end_raid(store, job_id):
    store.run("DELETE FROM raids WHERE job_id=?", job_id)


def recover(store):
    """The bot stopped while dice were falling: they fall again."""
    store.run("UPDATE raids SET state='ready' WHERE state='rolling'")


def reward(store, holder_id, now) -> int:
    """Coins for a robbery that was stopped, once a day while in office."""
    paid = store.run("UPDATE offices SET stopped_at=? WHERE player_id=? AND until>? AND stopped_at<=?",
                     now, holder_id, now, now - DAY).rowcount
    if paid:
        store.run("UPDATE players SET coins=coins+? WHERE id=?", STOPPED, holder_id)
    return STOPPED if paid else 0
