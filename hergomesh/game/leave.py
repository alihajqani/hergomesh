"""A player who leaves for good: what is deleted, and what the city keeps without a name.

The row in `players` stays, empty, because crews, votes and stories of others point at it. The Telegram
id stays in it for a week, so that nobody deletes and starts again and again for the first coins. For
somebody who is banned it stays for good, or leaving would lift the ban.

`gone` also remembers what is still to do outside of the database: old messages and the journal.
"""

import json
from dataclasses import dataclass, field

from hergomesh.game import dares
from hergomesh.game.errors import Refused
from hergomesh.game.rules import named

WAIT = 7 * 86400
OWN = ("skills", "tools", "daily_missions", "daily", "weaknesses", "guards", "officers", "offices", "looks", "chats",
       "openings", "cells", "escapes", "waiting", "open_plans", "no_paper", "studied", "square_calls",
       "crew_jobs")
# Numbers without a name after this: crews and votes of others, and what `stats` counts.
KEPT = ("seen", "jobs", "actions", "bounties", "event_members", "votes", "reports", "scene_reports", "scenes", "fights",
        "raids")
# Where a nickname may stand in a text: (table, its key, column).
TEXTS = (("actions", "id", "story"), ("papers", "day", "data"), ("events", "id", "data"), ("fights", "id", "data"),
         ("jobs", "id", "data"), ("places", "rowid", "card"), ("places", "rowid", "change"), ("scenes", "id", "title"),
         ("scenes", "id", "card"))
CODES = {"type", "kind", "state", "way", "move", "found", "hints"}  # fields of JSON that hold words of the program


@dataclass
class Left:
    refunds: list = field(default_factory=list)  # (Telegram id, coins) of who had put a price on this head


def tied(store, player_id, now) -> bool:
    """Whether others wait for the end of something that this player is in."""
    return bool(
        store.one("SELECT 1 FROM fights WHERE ? IN (attacker_id, target_id)"
                  " AND (state IN ('wait', 'ready', 'rolling') OR state='chase' AND ends_at>?)", player_id, now)
        or store.one("SELECT 1 FROM raids WHERE ? IN (player_id, holder_id)", player_id)
        or store.one(
            "SELECT 1 FROM events WHERE state!='done' AND (kind='heist' AND EXISTS("
            "  SELECT 1 FROM event_members WHERE event_id=events.id AND player_id=?)"
            " OR ? IN (json_extract(data, '$.thief'), json_extract(data, '$.plaintiff'), json_extract(data, '$.defendant'))"
            " OR EXISTS(SELECT 1 FROM json_each(data, '$.voters') WHERE value=?))", player_id, player_id, player_id))


def go(store, player_id, now, ghost, someone) -> Left:
    """Delete this player. `ghost` is the new name of the empty row, `someone` stands in old texts."""
    if player_id in store.busy or store.one("SELECT 1 FROM open_plans WHERE player_id=?", player_id):
        raise Refused("busy")
    if tied(store, player_id, now):
        raise Refused("leave_tied")
    player, left = store.player(player_id), Left()
    with store.tx():
        for table in OWN:
            store.run(f"DELETE FROM {table} WHERE player_id=?", player_id)
        store.run("DELETE FROM studied WHERE target_id=?", player_id)
        for row in store.all("SELECT p.tg_id, p.dm, p.banned, p.id, SUM(amount) AS coins FROM bounties JOIN players p"
                             " ON p.id=placer_id WHERE target_id=? AND claimed_by IS NULL GROUP BY p.id", player_id):
            store.run("UPDATE players SET coins=coins+? WHERE id=?", row["coins"], row["id"])
            if row["dm"] and not row["banned"]:
                left.refunds.append((row["tg_id"], row["coins"]))
        store.run("DELETE FROM bounties WHERE target_id=? AND claimed_by IS NULL", player_id)
        # A heist story belongs to its crew. Of a job only the counts stay.
        store.run("UPDATE actions SET hidden=1, story='' WHERE player_id=? AND kind!='heist'", player_id)
        store.run("UPDATE jobs SET data=json_object('steps', COALESCE(json_extract(data, '$.steps'), 0)),"
                  " state=CASE WHEN state IN ('open', 'chase') THEN 'dropped' ELSE state END WHERE player_id=?", player_id)
        _unname(store, player["nickname"], someone)
        dares.leave(store, player["tg_id"], now)
        store.run("UPDATE players SET nickname=?, neighborhood_id=1, moved_at=0, coins=0, energy=0, jail_until=0,"
                  " hospital_until=0, protected_until=0, dm=0, banned=1, betrayals=0, thefts=0 WHERE id=?",
                  ghost, player_id)
        store.run("INSERT INTO gone(player_id, until) VALUES(?,?)", player_id, None if player["banned"] else now + WAIT)
    return left


def _unname(store, nickname, someone):
    """Take the name out of what the city tells about others."""
    name = named([nickname])
    forms = list(dict.fromkeys((  # as it stands in a sentence, and in JSON
        nickname, json.dumps(nickname)[1:-1], json.dumps(nickname, ensure_ascii=False)[1:-1])))
    for table, key, column in TEXTS:
        for row in store.all(f"SELECT {key} AS key, {column} AS text FROM {table}"
                             f" WHERE {' OR '.join([f'instr({column}, ?)'] * len(forms))}", *forms):
            if column in ("story", "title"):
                text = name.sub(someone, row["text"])
            else:
                data = json.loads(row["text"])
                found = _retold(data, name, someone)
                text = row["text"] if found == data else json.dumps(found, ensure_ascii=table == "events")
            if text != row["text"]:  # a short name is part of many longer words
                store.run(f"UPDATE {table} SET {column}=? WHERE {key}=?", text, row["key"])


def _retold(data, name, someone):
    """The same data without the name. A nickname may also be a word of the program, such as `thief`."""
    if isinstance(data, dict):
        return {key: value if key in CODES else _retold(value, name, someone) for key, value in data.items()}
    if isinstance(data, list):
        return [_retold(value, name, someone) for value in data]
    return name.sub(someone, data) if isinstance(data, str) else data


# ---- afterwards

def until(store, player_id) -> float | None:
    """When somebody who left may start again; None for everybody else."""
    row = store.one("SELECT until FROM gone WHERE player_id=?", player_id)
    return row["until"] if row else None


def clear(store, now):
    """The week is over: the Telegram id goes too. A number below zero is nobody's private chat."""
    with store.tx():
        store.run("UPDATE players SET tg_id=-id WHERE id IN (SELECT player_id FROM gone WHERE until<=?)", now)
        store.run("DELETE FROM gone WHERE erased=1 AND COALESCE(until, 0)<=?", now)


def unfinished(store) -> list:
    return [row["player_id"] for row in store.all("SELECT player_id FROM gone WHERE erased=0 ORDER BY player_id")]


def posted(store, player_id) -> list:
    """The stories of this player that can still be read in a group or in the channel."""
    return [row["id"] for row in store.all(
        "SELECT DISTINCT a.id FROM actions a JOIN posts ON posts.action_id=a.id"
        " WHERE a.player_id=? AND a.kind!='heist' ORDER BY a.id", player_id)]


def finished(store, player_id):
    store.run("UPDATE gone SET erased=1 WHERE player_id=?", player_id)
