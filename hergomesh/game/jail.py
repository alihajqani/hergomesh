"""What a prisoner can do: once in each stay, hear something from a cellmate or train.

It costs no energy. A chance that brings nothing is not used up.
"""

from hergomesh.game import body, operations, seeds, world
from hergomesh.game.errors import Refused


def may(store, player_id, now) -> bool:
    """A stay is known by the moment it ends, as in `plans.may_escape`."""
    player = store.player(player_id)
    return player["jail_until"] > now and not player["banned"] and not store.one(
        "SELECT 1 FROM cells WHERE player_id=? AND jail_until=?", player_id, player["jail_until"])


def _check(store, player_id, now):
    player = store.player(player_id)
    if player["banned"]:
        raise Refused("banned")
    if player["jail_until"] <= now:
        raise Refused("free")
    if not may(store, player_id, now):
        raise Refused("cell_used")


def _use(store, player_id):
    store.run("INSERT OR REPLACE INTO cells(player_id, jail_until)"
              " SELECT id, jail_until FROM players WHERE id=?", player_id)


def talk(store, player_id, now) -> operations.Lead:
    """The cellmate knows something about the open job."""
    _check(store, player_id, now)
    with store.tx():
        lead = operations.overhear(store, player_id, now)
        _use(store, player_id)
    return lead


def train(store, player_id, now) -> body.Training:
    """Strength is the one thing that a cell has room for."""
    _check(store, player_id, now)
    strength = world.find_thing(store, "skill", seeds.BODY[0])["id"]
    with store.tx():
        result = body.train(store, player_id, strength, now, jailed=True)
        operations.touch(store, player_id, now)
        _use(store, player_id)
    return result
