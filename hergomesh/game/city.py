"""The neighborhood chain and the city-wide events."""

from dataclasses import dataclass

from hergomesh.game.errors import Refused, check_free
from hergomesh.game.rules import (CHAIN_SECONDS, CITY_POT, CITY_SECONDS, EVENT_COST)


@dataclass
class CityOutcome:
    winner: int | None  # neighborhood id
    shares: dict  # player id -> coins
    pot: int = CITY_POT


def chain_step(store, neighborhood_id, now) -> int:
    """Add one success to the neighborhood's chain and return its length; 0 without a group."""
    hood = store.neighborhood(neighborhood_id)
    if hood["chat_id"] is None:
        return 0
    links = hood["chain_links"] + 1 if now - hood["chain_at"] < CHAIN_SECONDS else 1
    store.run("UPDATE neighborhoods SET chain_links=?, chain_at=? WHERE id=?",
              links, now, neighborhood_id)
    return links


def open_city_event(store, now):
    if store.one("SELECT 1 FROM events WHERE kind='city' AND state!='done'"):
        return None
    return store.new_event("city", None, "join", now + CITY_SECONDS, now)


def join_city(store, event_id, player_id, now) -> str:
    event = store.event(event_id)
    if not event or event["kind"] != "city" or event["state"] != "join" or now >= event["ends_at"]:
        return "closed"
    player = store.player(player_id)
    check_free(player, now)
    if store.one("SELECT 1 FROM event_members WHERE event_id=? AND player_id=?",
                 event_id, player_id):
        return "already"
    if store.energy(player_id, now) < EVENT_COST:
        raise Refused("no_energy")
    with store.tx():
        store.run("UPDATE players SET energy=energy-? WHERE id=?", EVENT_COST, player_id)
        # The role column keeps the neighborhood the player fought for.
        store.run("INSERT INTO event_members(event_id, player_id, role) VALUES(?,?,?)",
                  event_id, player_id, str(player["neighborhood_id"]))
    return "joined"


def resolve_city(store, event_id, now, rng):
    """Draw one tap; its neighborhood wins and shares the pot. None if not open."""
    event = store.event(event_id)
    if not event or event["kind"] != "city" or event["state"] != "join":
        return None
    members = store.members(event_id)
    with store.tx():
        store.set_event(event_id, "done")
        if not members:
            return CityOutcome(None, {})
        winner = members[rng.randrange(len(members))]["role"]
        winners = [m["player_id"] for m in members if m["role"] == winner]
        share = CITY_POT // len(winners)
        for player_id in winners:
            store.run("UPDATE players SET coins=coins+? WHERE id=?", share, player_id)
    return CityOutcome(int(winner), {player_id: share for player_id in winners})
