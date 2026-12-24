"""The standing guard of a player: what answers an attack when the player does not.

It carries at most two tools that the player picked. "Do not disturb" (`quiet`) means that the
player is never asked and the guard answers at once.
"""

import json

from hergomesh.game import body
from hergomesh.game.errors import Refused

ARMS = 2


def _row(store, player_id):
    return store.one("SELECT * FROM guards WHERE player_id=?", player_id)


def quiet(store, player_id) -> bool:
    row = _row(store, player_id)
    return bool(row and row["quiet"])


def tools(store, player_id) -> list:
    """The ids of the picked tools that the player still has."""
    row = _row(store, player_id)
    owned = {tool["id"] for tool in body.tools(store, player_id)}
    return [thing_id for thing_id in json.loads(row["tools"]) if thing_id in owned] if row else []


def toggle_quiet(store, player_id) -> bool:
    store.run("INSERT INTO guards(player_id, quiet) VALUES(?,1)"
              " ON CONFLICT DO UPDATE SET quiet=1-quiet", player_id)
    return quiet(store, player_id)


def toggle(store, player_id, thing_id):
    """Give a tool to the guard, or take it back."""
    picked = tools(store, player_id)
    if thing_id in picked:
        picked.remove(thing_id)
    elif not any(tool["id"] == thing_id for tool in body.tools(store, player_id)):
        raise Refused("unknown_thing")
    elif len(picked) >= ARMS:
        raise Refused("watch_full")
    else:
        picked.append(thing_id)
    store.run("INSERT INTO guards(player_id, tools) VALUES(?,?)"
              " ON CONFLICT DO UPDATE SET tools=excluded.tools", player_id, json.dumps(picked))


def can_answer(store, player, now) -> bool:
    """Whether this player can be asked something that will not wait long."""
    return bool(player["dm"] and player["jail_until"] <= now and player["hospital_until"] <= now
                and not quiet(store, player["id"]))
