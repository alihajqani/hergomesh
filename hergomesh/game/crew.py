"""The crew («نوچه»): what people win and lose in a dare, and what it is good for in the city.

One of them does one job and is gone. Who has a big crew can still give out only a few jobs a day, so nobody
gets far with a second account. The count itself is in `game/dares.py`, for people who are not players yet too.
"""

from hergomesh.game import dares, operations
from hergomesh.game.errors import Refused

DAY = 86400
A_DAY = 3  # jobs of one player


def count(store, player_id, now) -> int:
    row = store.one("SELECT id FROM dare_people WHERE tg_id=?", store.player(player_id)["tg_id"])
    return dares.crew(store, row["id"], now) if row else dares.START


def jobs_left(store, player_id, now) -> int:
    done = store.one("SELECT COUNT(*) FROM crew_jobs WHERE player_id=? AND at>=?", player_id, now // DAY * DAY)[0]
    return max(0, A_DAY - done)


def _send(store, player_id, kind, now):
    """One of them goes. Inside the transaction of what they do."""
    if not count(store, player_id, now):
        raise Refused("crew_none")
    if not jobs_left(store, player_id, now):
        raise Refused("crew_tired")
    dares.add_crew(store, dares.person(store, store.player(player_id)["tg_id"]), -1, now)
    store.run("INSERT INTO crew_jobs(player_id, kind, at) VALUES(?,?,?)", player_id, kind, now)


def free(store, player_id, now):
    """One of them goes to jail, and the player comes out."""
    player = store.player(player_id)
    if player["banned"]:
        raise Refused("banned")
    if player["jail_until"] <= now:
        raise Refused("free")
    with store.tx():
        _send(store, player_id, "free", now)
        store.run("UPDATE players SET jail_until=0 WHERE id=?", player_id)


def look(store, player_id, job_id, known, now) -> operations.Lead:
    """What a scout would find, for sure and without energy. The button says for which job it was drawn and how much
    was known then, so a second tap and an old message send nobody."""
    operations.scout_odds(store, player_id, now)  # refuses whatever stops a scout
    job = operations.current(store, player_id, now)
    if (job.id, operations.known(job)) != (job_id, known):
        raise Refused("crew_gone")
    with store.tx():
        _send(store, player_id, "look", now)
        return operations.overhear(store, player_id, now, sent=True)


def may_look(store, player_id, now) -> bool:
    if not count(store, player_id, now) or not jobs_left(store, player_id, now):
        return False
    try:
        operations.scout_odds(store, player_id, now)
    except Refused:
        return False
    return True


def week(store, now) -> dict:
    """The jobs of the last seven days, and in `used` how many of the people who finished a round in that time gave
    one: (percent, people). Most of these people are not players, and that is what the number is for."""
    since = now - 7 * DAY
    jobs = dict(store.all("SELECT kind, COUNT(*) FROM crew_jobs WHERE at>? GROUP BY kind", since))
    people, used = store.one(
        "WITH done AS (SELECT attacker_id, defender_id FROM dares WHERE state IN ('passed', 'caught') AND done_at>?)"
        " SELECT COUNT(*), COUNT(CASE WHEN EXISTS(SELECT 1 FROM players JOIN crew_jobs ON player_id=players.id"
        "  WHERE players.tg_id=dare_people.tg_id AND at>?) THEN 1 END) FROM dare_people"
        " WHERE id!=? AND id IN (SELECT attacker_id FROM done UNION SELECT defender_id FROM done)",
        since, since, dares.house(store))
    return {"free": jobs.get("free", 0), "look": jobs.get("look", 0),
            "used": (round(100 * used / people), people) if people else None}
