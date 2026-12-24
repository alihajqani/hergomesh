"""Who did it? A robbery whose thief is still a secret: three true clues and four suspects.

All three clues fit the thief, and each other suspect misses at least one. A player may ask about
one suspect, which tells about one clue, and accuse one. So nobody can solve it alone for sure:
they have to talk, and the thief may talk too. A case is an event like a trial (`events`, `votes`
and `event_members`), and needs no model.
"""

import json
import random
from collections import Counter
from dataclasses import dataclass, field

from hergomesh.game import officer, seeds, world
from hergomesh.game.errors import Refused
from hergomesh.store import CENTER_ID

DAY = 86400
OPEN_SECONDS = 6 * 3600  # long enough for people who are not here at the same time
SUSPECTS = 4
POOL = 10  # the others come from this many players, the neighbors first
AWAY = 14  # days without playing, after which nobody would suspect a player
FINE = 30  # percent of the loot, for those who were right
GLORY, GLORY_MAX, GLORY_VOTES = 15, 150, 2  # percent for a thief whom this many could not find
SORRY = 50  # coins for an innocent whom the neighborhood blames


@dataclass
class Verdict:
    kind: str  # caught, blamed, away or cancelled
    title: str
    thief: int
    action: int
    votes: int = 0  # without that of the thief
    right: list = field(default_factory=list)  # who accused the thief
    fine: int = 0
    blamed: int | None = None  # the innocent
    glory: int = 0
    accusers: list = field(default_factory=list)


# ---- opening

def clue(kind, name) -> dict:
    """A clue about a tool or a helper that the thief really used."""
    return {key: text.format(name) for key, text in zip(("clue", "yes", "no"), seeds.CLUES[kind])}


def _clues(store, ways, luck):
    things = [world.thing(store, way["id"]) for way in ways if "id" in way]
    real = [clue(thing["type"], thing["name"]) for thing in things if thing["type"] in seeds.CLUES]
    found = luck.sample(real, min(len(real), 2))
    found += [dict(zip(("clue", "yes", "no"), trace)) for trace in luck.sample(seeds.TRACES, 3 - len(found))]
    luck.shuffle(found)
    return found


def open_case(store, player_id, action_id, hood_id, title, coins, ways, now, luck=random) -> int | None:
    """Open the case of a job that was just won. None where it could not be a riddle."""
    hood, thief = store.neighborhood(hood_id), store.player(player_id)
    if hood_id != CENTER_ID and not (hood["chat_id"] and hood["events_on"]):
        return None
    if store.one("SELECT 1 FROM events WHERE kind='case' AND ((neighborhood_id=? AND state!='done')"
                 " OR (json_extract(data, '$.thief')=? AND created_at>?))", hood_id, player_id, now - DAY):
        return None
    others = [row["id"] for row in store.all(
        "SELECT p.id, MAX(seen.day) AS day FROM players p JOIN seen ON seen.player_id=p.id"
        " WHERE p.banned=0 AND p.id!=? AND p.jail_until<=? AND p.hospital_until<=? GROUP BY p.id HAVING day>?"
        " ORDER BY p.neighborhood_id IN (?, ?) DESC, day DESC, p.id LIMIT ?",
        player_id, now, now, int(now // DAY) - AWAY, hood_id, thief["neighborhood_id"], POOL)]
    if len(others) < SUSPECTS - 1:
        return None
    suspects = [player_id, *luck.sample(others, SUSPECTS - 1)]
    luck.shuffle(suspects)
    fits = []
    for suspect in suspects:
        missing = () if suspect == player_id else luck.sample(range(3), luck.choice((1, 2, 2)))
        fits.append([number not in missing for number in range(3)])
    return store.new_event("case", hood_id, "open", now + OPEN_SECONDS, now, {
        "thief": player_id, "action": action_id, "title": title, "coins": coins, "suspects": suspects,
        "clues": _clues(store, ways, luck), "fits": fits})


# ---- playing

def _open(store, event_id, player_id, index, now, hood_id) -> dict:
    event = store.event(event_id)
    if not event or event["kind"] != "case" or event["state"] == "done" or now >= event["ends_at"]:
        raise Refused("case_closed")
    data = json.loads(event["data"])
    if index not in range(len(data["suspects"])):
        raise Refused("case_closed")
    if hood_id != event["neighborhood_id"] and player_id not in data["suspects"]:
        raise Refused("case_foreign")
    return data


def ask(store, event_id, player_id, index, now, hood_id) -> tuple:
    """Ask around about one suspect: (suspect, number of the clue, clue, whether it fits, whether this was asked before).
    The next one who asks about the same suspect hears of the next clue."""
    data = _open(store, event_id, player_id, index, now, hood_id)
    asked = store.one("SELECT role, choice FROM event_members WHERE event_id=? AND player_id=?", event_id, player_id)
    if asked:
        index, number = int(asked["role"]), int(asked["choice"])
    else:
        number = store.one("SELECT COUNT(*) FROM event_members WHERE event_id=? AND role=?",
                           event_id, str(index))[0] % len(data["clues"])
        store.run("INSERT INTO event_members(event_id, player_id, role, choice) VALUES(?,?,?,?)",
                  event_id, player_id, str(index), str(number))
    return data["suspects"][index], number + 1, data["clues"][number], data["fits"][index][number], bool(asked)


def accuse(store, event_id, player_id, index, now, hood_id) -> int:
    """Name a suspect, once and for good. Returns the suspect."""
    data = _open(store, event_id, player_id, index, now, hood_id)
    if data["suspects"][index] == player_id:
        raise Refused("case_self")
    if not store.run("INSERT OR IGNORE INTO votes(event_id, voter_id, choice) VALUES(?,?,?)",
                     event_id, player_id, index).rowcount:
        raise Refused("case_accused")
    return data["suspects"][index]


def accusations(store, event_id) -> Counter:
    """How many accused each place in the list."""
    return Counter(row["choice"] for row in store.all("SELECT choice FROM votes WHERE event_id=?", event_id))


# ---- the end

def resolve(store, event_id, now) -> Verdict | None:
    """Close a case whose time is over, once. The suspect with the most accusations is the one the
    neighborhood means; on a tie it means nobody."""
    event = store.event(event_id)
    if not event or event["kind"] != "case" or event["state"] == "done":
        return None
    data = json.loads(event["data"])
    thief, place = data["thief"], data["suspects"].index(data["thief"])
    votes = store.all("SELECT voter_id, choice FROM votes WHERE event_id=? ORDER BY rowid", event_id)
    result = Verdict("away", data["title"], thief, data["action"], sum(v["voter_id"] != thief for v in votes),
                     accusers=[vote["voter_id"] for vote in votes if vote["voter_id"] != thief])
    top = accusations(store, event_id).most_common(2)
    named = top[0][0] if top and (len(top) == 1 or top[0][1] > top[1][1]) else None
    with store.tx():
        if store.player(thief)["banned"]:
            result.kind = "cancelled"
        elif named == place:
            result.kind = "caught"
            result.right = [vote["voter_id"] for vote in votes if vote["choice"] == place]
            result.fine = min(data["coins"] * FINE // 100, store.player(thief)["coins"])
            _pay(store, thief, -result.fine)
            for player_id in result.right:
                _pay(store, player_id, result.fine // len(result.right))
            officer.meet(store, thief, "exposed", data["title"], now)
        else:
            if named is not None:
                result.kind, result.blamed = "blamed", data["suspects"][named]
                _pay(store, result.blamed, SORRY)
            if result.votes >= GLORY_VOTES:
                result.glory = min(GLORY_MAX, data["coins"] * GLORY // 100)
                _pay(store, thief, result.glory)
            officer.meet(store, thief, "unsolved", data["title"], now)
        store.update_event_data(event_id, secret=result.kind in ("blamed", "away"))
        store.set_event(event_id, "done", now)
    return result


def _pay(store, player_id, coins):
    store.run("UPDATE players SET coins=coins+? WHERE id=?", coins, player_id)


def own(store, event_id, player_id) -> dict:
    """The thief who got away wants everybody to know. Returns the case."""
    event = store.event(event_id)
    data = json.loads(event["data"]) if event and event["kind"] == "case" else {}
    if data.get("thief") != player_id:
        raise Refused("case_not_you")
    if event["state"] != "done":
        raise Refused("case_open")
    if not data.get("secret"):
        raise Refused("already")
    store.update_event_data(event_id, secret=False)
    return data | {"hood": event["neighborhood_id"]}


def hush(store, event_id):
    """The boast did not reach the neighborhood, so it may be tried again."""
    store.update_event_data(event_id, secret=True)


# ---- what others may know

def of_action(store, action_id):
    """The case that keeps the thief of this story secret, if there is one."""
    return store.one("SELECT id, state FROM events WHERE kind='case' AND json_extract(data, '$.action')=?"
                     " AND (state!='done' OR json_extract(data, '$.secret')=1)", action_id)


def masked(store) -> dict:
    """Stories that would tell who did it: action id -> (title of the job, neighborhood)."""
    return {row["action"]: (row["title"], row["hood"]) for row in store.all(
        "SELECT json_extract(e.data, '$.action') AS action, json_extract(e.data, '$.title') AS title, n.name AS hood"
        " FROM events e JOIN neighborhoods n ON n.id=e.neighborhood_id WHERE e.kind='case'"
        " AND (e.state!='done' OR json_extract(e.data, '$.secret')=1)")}


def solved_since(store, since) -> list:
    """Stories that stopped being a secret after this moment."""
    return [row["action"] for row in store.all(
        "SELECT json_extract(data, '$.action') AS action FROM events WHERE kind='case' AND state='done'"
        " AND ends_at>? AND json_extract(data, '$.secret')=0", since)]


def recent(store, since, limit) -> list:
    """The cases of the newspaper: open ones, and those that ended after this moment."""
    rows = store.all(
        "SELECT e.state, e.data, n.name AS hood, p.nickname, p.banned FROM events e"
        " JOIN neighborhoods n ON n.id=e.neighborhood_id JOIN players p ON p.id=json_extract(e.data, '$.thief')"
        " WHERE e.kind='case' AND p.banned=0 AND (e.state!='done' OR e.ends_at>?) ORDER BY e.id DESC LIMIT ?",
        since, limit)
    found = []
    for row in rows:
        data = json.loads(row["data"])
        state = "open" if row["state"] != "done" else "away" if data.get("secret") else "known"
        found.append({"title": data["title"], "hood": row["hood"], "state": state,
                      "name": row["nickname"] if state == "known" else None})
    return found


def visible(store, player, now) -> list:
    """The open cases where this player has a say."""
    return [row["id"] for row in store.all(
        "SELECT id FROM events e WHERE kind='case' AND state!='done' AND ends_at>? AND (neighborhood_id=? OR"
        " EXISTS(SELECT 1 FROM json_each(e.data, '$.suspects') WHERE value=?)) ORDER BY id DESC",
        now, player["neighborhood_id"], player["id"])]


def untold(store, now) -> list:
    """Open cases that have not reached everybody who should hear of them."""
    return store.all("SELECT e.*, n.chat_id FROM events e JOIN neighborhoods n ON n.id=e.neighborhood_id"
                     " WHERE e.kind='case' AND e.state!='done' AND e.ends_at>?"
                     " AND json_extract(e.data, '$.told') IS NULL ORDER BY e.id", now)


def to_tell(store, event_id, now) -> list:
    """The innocent suspects who hear of it in private: at most once a day, and only who has been
    here lately and wants to be disturbed."""
    event = store.event(event_id)
    data = json.loads(event["data"])
    return store.all(
        "SELECT p.* FROM players p LEFT JOIN guards g ON g.player_id=p.id WHERE p.dm=1 AND p.banned=0"
        " AND COALESCE(g.quiet, 0)=0 AND p.id!=? AND p.id IN (SELECT value FROM json_each(?))"
        " AND p.id IN (SELECT player_id FROM seen WHERE day>?)"
        " AND NOT EXISTS(SELECT 1 FROM events o, json_each(o.data, '$.suspects') s WHERE o.kind='case' AND o.id!=?"
        " AND o.created_at>? AND s.value=p.id) ORDER BY p.id",
        data["thief"], json.dumps(data["suspects"]), int(now // DAY) - 3, event_id, now - DAY)
