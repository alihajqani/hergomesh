"""The city court: who betrayed the crew, and lawsuits against attackers."""

from collections import Counter
from dataclasses import dataclass

from hergomesh.game.errors import Refused
from hergomesh.game.rules import JAIL_SECONDS, VOTE_SECONDS

DAY = 86400


@dataclass
class TrialOutcome:
    kind: str  # betrayal or lawsuit
    punished: int | None = None
    correct: bool | None = None  # betrayal only: was the traitor found
    returned: int = 0


def open_lawsuit(store, plaintiff_id, action_id, now) -> int:
    action = store.one("SELECT * FROM actions WHERE id=?", action_id)
    if not action or action["target_id"] != plaintiff_id or not action["success"]:
        raise Refused("not_victim")
    if store.one("SELECT 1 FROM fights WHERE action_id=? AND state='caught'", action_id):
        raise Refused("got_back")
    hood = store.neighborhood(store.player(plaintiff_id)["neighborhood_id"])
    if hood["chat_id"] is None:
        raise Refused("no_group")
    if store.one("SELECT 1 FROM events WHERE kind='trial' AND json_extract(data, '$.action')=?",
                 action_id):
        raise Refused("used")
    if store.one("SELECT 1 FROM events WHERE kind='trial' AND created_at>? AND"
                 " json_extract(data, '$.defendant')=?", now - DAY, action["player_id"]):
        raise Refused("already_today")
    return store.new_event(
        "trial", hood["id"], "vote", now + VOTE_SECONDS, now,
        {"type": "lawsuit", "plaintiff": plaintiff_id, "defendant": action["player_id"],
         "action": action_id, "amount": action["delta"]})


def vote(store, event_id, voter_id, choice, now, chat_neighborhood) -> str:
    """In a betrayal case the choice is a suspect; in a lawsuit 1 is guilty and 0 is not."""
    event = store.event(event_id)
    if not event or event["kind"] != "trial" or event["state"] != "vote" or now >= event["ends_at"]:
        return "closed"
    data = store.event_data(event_id)
    if data["type"] == "betrayal":
        allowed = voter_id in data["voters"] and choice in data["suspects"]
    else:
        parties = (data["plaintiff"], data["defendant"])
        allowed = (chat_neighborhood == event["neighborhood_id"] and choice in (0, 1)
                   and voter_id not in parties)
    if not allowed:
        return "not_allowed"
    added = store.run("INSERT OR IGNORE INTO votes(event_id, voter_id, choice) VALUES(?,?,?)",
                      event_id, voter_id, choice).rowcount
    return "ok" if added else "already"


def resolve_trial(store, event_id, now):
    """Apply the verdict once; None if the case is not open."""
    event = store.event(event_id)
    if not event or event["kind"] != "trial" or event["state"] != "vote":
        return None
    data = store.event_data(event_id)
    votes = Counter(row["choice"] for row in
                    store.all("SELECT choice FROM votes WHERE event_id=?", event_id))
    result = TrialOutcome(data["type"])
    with store.tx():
        if data["type"] == "betrayal":
            _betrayal(store, result, data, votes)
        elif votes[1] > votes[0]:
            result.punished = data["defendant"]
            result.returned = _take(store, data["defendant"], data["amount"])
            _give(store, data["plaintiff"], result.returned)
        if result.punished:
            store.run("UPDATE players SET jail_until=? WHERE id=?",
                      now + JAIL_SECONDS, result.punished)
        store.set_event(event_id, "done")
    return result


def _betrayal(store, result, data, votes):
    # Nothing was paid or counted before the verdict: it would have named the traitor.
    store.run("UPDATE players SET betrayals=betrayals+1, thefts=thefts+1 WHERE id=?",
              data["traitor"])
    top = votes.most_common(2)
    if top and (len(top) == 1 or top[0][1] > top[1][1]):  # on a tie nobody is punished
        result.punished = top[0][0]
        result.correct = result.punished == data["traitor"]
    if result.correct:
        result.returned = data["loot"]
        others = [p for p in data["voters"] if p != data["traitor"]]
        for player_id in others:
            _give(store, player_id, result.returned // len(others))
    else:
        _give(store, data["traitor"], data["loot"])


def _take(store, player_id, amount) -> int:
    """Take up to this many coins from a player and return how many were there."""
    amount = min(amount, store.player(player_id)["coins"])
    store.run("UPDATE players SET coins=coins-? WHERE id=?", amount, player_id)
    return amount


def _give(store, player_id, amount):
    store.run("UPDATE players SET coins=coins+? WHERE id=?", amount, player_id)
