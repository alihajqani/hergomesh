"""The dare: a duel between two people who know each other, on a card in any chat.

The attacker picks a real way in secret and claims one, true or not. The rival puts a guard at one
way. Who sends a card or taps on one is a person here, not a player of the city. No dice, no coins
and no model: only the crew, some of whom go over from the loser to the winner. What a crew does in the city is
in `game/crew.py`.

A card is known by the id that Telegram gives to it (`inline_id`). What it still has to show is a
version number, so that a restart or an outage does not lose the last edit.

In the square (see `game/square.py`) the bot itself sends the card. There a round has a stake, its author
chooses on the card, and the night guard takes the seat that stays empty. Such a card is known by the
number of its message.
"""

import json
import random
import secrets
import unicodedata
from dataclasses import dataclass

from hergomesh.game import square
from hergomesh.game.errors import Refused
from hergomesh.game.rules import BLANKS, HALF_SPACE, clean_text

DAY = 86400
TEHRAN = 12600  # seconds before UTC
WAYS = ("door", "window", "roof")
PASSED, CAUGHT = 1, 2  # of the crew, for the attacker who gets through, and for the right guard
START = 10  # the crew on Saturday, for who has fewer
DAILY = 3  # how many one person can take from another in a day
OPEN = DAY
VOTING = 60  # seconds between the guard and the result, in a group
VOTES_EVERY = 10  # seconds between two edits that only count votes
RETRY = 10  # seconds after an edit that was refused; twice as many each time
TRIES = 10
TAPS_WAIT = 120
FORGET = 2 * DAY
NUDGE_AFTER = 600
SQUARE = square.CHAT
PICKING = 60  # seconds that the author of a card in the square has to choose
SEAT = 90  # seconds until the night guard sits down
SQUARE_VOTING = 30
SQUARE_DAILY = 6  # as DAILY, for stakes of up to three
SQUARE_LIVE = 4  # open cards at the same time
AWAKE = (9, 23)  # hours in Tehran
HOUSE_PAYS = 1  # for the first win of a night against the night guard, so that an evening alone is worth something
NAME_LIMIT = 24
TWO = ("private", "sender")  # chats without anybody who could vote

_secret = random.SystemRandom()


@dataclass
class Row:
    slot: int  # its place in the secret order; the only thing that a button tells
    claim: str
    real: str


@dataclass
class Hand:
    """What an attacker can send now."""
    token: str
    person_id: int
    name: str | None
    rows: list
    line: int
    crowd: bool
    targeted: bool

    def slot(self, real, claim) -> int:
        return next(row.slot for row in self.rows if (row.real, row.claim) == (real, claim))


@dataclass
class Card:
    """What a card shows. The way and the guard are None until the round is over."""
    id: int
    state: str  # picking, open, guarded, passed, caught, peace, expired, cancelled
    attacker: str | None
    rival: str | None
    claim: str
    real: str | None
    guard: str | None
    line: int
    crowd: bool
    targeted: bool
    votes: tuple  # how many say (true, bluff)
    past: tuple  # finished cards of the attacker, and how many of their claims were true
    score: tuple | None  # of the attacker and the rival, all rounds
    crew: tuple | None  # of the attacker and the rival, right after this round
    moved: int
    flagged: str | None
    version: int
    stake: int = 1
    square: bool = False
    house: bool = False  # the rival is the night guard
    message_id: int | None = None
    pictured: bool = False


def clean_name(name) -> str | None:
    """A Telegram name without links, numbers and marks that would change the card."""
    text = clean_text(unicodedata.normalize("NFKC", name or ""), 200)
    kept = "".join(" " if c in "./@#" + BLANKS else c for c in text
                   if c == HALF_SPACE or unicodedata.category(c)[0] not in "CM" or "\u064b" <= c <= "\u0655")
    return " ".join(kept.split())[:NAME_LIMIT].strip() or None


# ---- people and their crew

def person(store, tg_id) -> int:
    row = store.one("SELECT id FROM dare_people WHERE tg_id=?", tg_id)
    return row["id"] if row else store.run("INSERT INTO dare_people(tg_id) VALUES(?)", tg_id).lastrowid


def house(store) -> int:
    """The night guard, who is a person here so that there is a score against him."""
    return person(store, square.HOUSE)


def _week(now):
    return (int(now // DAY) - 2) // 7  # 1970-01-03 was a Saturday


def crew(store, person_id, now) -> int:
    """How many this person has. The column and the key in `after` are still called honor, which people bet before:
    the version before this one must be able to go on with the database."""
    row = store.one("SELECT week, honor FROM dare_people WHERE id=?", person_id)
    return row["honor"] if row["week"] == _week(now) else max(START, row["honor"])


def add_crew(store, person_id, count, now):
    store.run("UPDATE dare_people SET honor=?, week=? WHERE id=?",
              crew(store, person_id, now) + count, _week(now), person_id)


def _taken(store, winner, loser, now) -> int:
    """What this winner already took from this loser today, in both roles."""
    return store.one(
        "SELECT COALESCE(SUM(moved), 0) FROM dares WHERE done_at>=? AND ("
        "(state='passed' AND attacker_id=? AND defender_id=?) OR (state='caught' AND defender_id=? AND attacker_id=?))",
        now // DAY * DAY, winner, loser, winner, loser)[0]


# ---- two people

def _pair(store, one, two):
    """(points of one, points of two, the flag of one, the flag of two)"""
    a, b = sorted((one, two))
    row = store.one("SELECT * FROM dare_pairs WHERE a_id=? AND b_id=?", a, b)
    if not row:
        return 0, 0, 0, 0
    found = row["a_points"], row["b_points"], row["a_flag"], row["b_flag"]
    return found if one == a else (found[1], found[0], found[3], found[2])


def _set_pair(store, one, two, points=0, flag=None):
    """Change the side of `one`."""
    side = "a" if one < two else "b"
    a, b = sorted((one, two))
    store.run("INSERT OR IGNORE INTO dare_pairs(a_id, b_id) VALUES(?,?)", a, b)
    store.run(f"UPDATE dare_pairs SET {side}_points={side}_points+?, {side}_flag=COALESCE(?, {side}_flag)"
              " WHERE a_id=? AND b_id=?", points, flag, a, b)


# ---- the hand and the card

def _row(store, dare_id):
    return store.one("SELECT * FROM dares WHERE id=?", dare_id)


def _other(dare, person_id):
    """The rival of this person in a finished round, or None."""
    if not dare or dare["state"] not in ("passed", "caught") or person_id not in (dare["attacker_id"], dare["defender_id"]):
        return None
    return dare["defender_id"] if person_id == dare["attacker_id"] else dare["attacker_id"]


def _answer_to(store, again, person_id) -> tuple:
    """(card, rival) of a revenge for this card; (None, None) where an ordinary card is all there can be."""
    parent = _row(store, again) if again else None
    rival = _other(parent, person_id)
    if rival is None or rival == house(store) or _pair(store, person_id, rival)[3]:  # the white flag of the other one
        return None, None
    return parent["id"], rival


def offer(store, tg_id, name, chat_type, again, now) -> Hand:
    """All the cards this person can send. `again` is the card whose button they tapped."""
    with store.tx():
        me = person(store, tg_id)
        parent_id, target = _answer_to(store, again, me)
        ways = [(claim, real) for claim in WAYS for real in (claim, *(w for w in WAYS if w != claim))]
        order = _secret.sample(ways, len(ways))
        token, line, crowd = secrets.token_hex(6), _secret.randrange(1000), chat_type not in TWO
        store.run("INSERT INTO dare_hands(token, person_id, name, ways, line, crowd, parent_id, target_id, created_at)"
                  " VALUES(?,?,?,?,?,?,?,?,?)", token, me, clean_name(name), json.dumps(order), line, crowd,
                  parent_id, target, now)
    return Hand(token, me, clean_name(name), [Row(order.index(way), *way) for way in ways], line, crowd, target is not None)


def played(store, inline_id, token, slot, now) -> int | None:
    """The card with this id is in a chat. Telegram tells so, or else the first tap on it."""
    known = store.one("SELECT id FROM dares WHERE inline_id=?", inline_id)
    if known:
        return known["id"]
    hand = store.one("SELECT * FROM dare_hands WHERE token=?", token)
    if not hand or not 0 <= slot < len(WAYS) ** 2:
        return None
    claim, real = json.loads(hand["ways"])[slot]
    me, target = hand["person_id"], hand["target_id"]
    with store.tx():
        if target:
            _set_pair(store, me, target, flag=0)
        return store.run(
            "INSERT INTO dares(inline_id, state, attacker_id, target_id, claim, real, line, crowd, parent_id, names,"
            " created_at, ends_at) VALUES(?,'open',?,?,?,?,?,?,?,?,?,?)", inline_id, me, target, claim, real,
            hand["line"], hand["crowd"], hand["parent_id"], json.dumps({me: hand["name"] or ""}),
            hand["created_at"], hand["created_at"] + OPEN).lastrowid


# ---- a card in the square, before somebody sits down

def live(store) -> int:
    """How many cards are open in the square."""
    return store.one("SELECT COUNT(*) FROM dares WHERE done_at IS NULL AND chat=?", SQUARE)[0]


def open_square(store, tg_id, name, stake, now, again=None) -> int:
    """A card on which the author still has to choose. It goes to the chat after this: see `posted` and `drop`."""
    if stake not in square.STAKES:
        raise Refused("square_range")
    with store.tx():
        me = person(store, tg_id)
        if stake > highest_stake(store, tg_id, now):
            raise Refused("square_poor")
        if store.one("SELECT 1 FROM dares WHERE attacker_id=? AND done_at IS NULL AND chat=?", me, SQUARE):
            raise Refused("square_one")
        if live(store) >= SQUARE_LIVE:
            raise Refused("square_full")
        parent_id, target = _answer_to(store, again, me)
        names = {me: clean_name(name) or ""}
        if target:
            _set_pair(store, me, target, flag=0)
            names[target] = json.loads(_row(store, parent_id)["names"]).get(str(target)) or ""
        return store.run(
            "INSERT INTO dares(inline_id, state, attacker_id, target_id, claim, real, line, crowd, chat, parent_id, names,"
            " stake, created_at, ends_at) VALUES(?,'picking',?,?,'','',?,1,?,?,?,?,?,?)", f"s:{secrets.token_hex(8)}", me,
            target, _secret.randrange(1000), SQUARE, parent_id, json.dumps(names), stake, now, now + PICKING).lastrowid


def posted(store, dare_id, message_id, pictured):
    store.run("UPDATE dares SET message_id=?, pictured=? WHERE id=?", message_id, int(pictured), dare_id)


def drop(store, dare_id):
    """The card did not reach the chat, so it never was there. A tap on it would have proved that it did."""
    store.run("DELETE FROM dares WHERE id=? AND message_id IS NULL", dare_id)


def found(store, dare_id, message_id, pictured):
    """Somebody tapped the card, so this is its message. The number is lost when the bot stops right after sending."""
    store.run("UPDATE dares SET message_id=?, pictured=? WHERE id=? AND message_id IS NULL",
              message_id, int(pictured), dare_id)


def moved(store):
    """The group of the square got a new number. Its messages stayed in the old chat, where nobody can edit them."""
    store.run("UPDATE dares SET message_id=NULL WHERE chat=?", SQUARE)


def running(store, dare_id) -> bool:
    return _row(store, dare_id)["done_at"] is None


def in_square(store, dare_id) -> bool:
    return bool(store.one("SELECT 1 FROM dares WHERE id=? AND chat=?", dare_id, SQUARE))


def highest_stake(store, tg_id, now) -> int:
    """A player must be able to pay twice the stake. The lowest one is for everybody."""
    has = crew(store, person(store, tg_id), now)
    return max([stake for stake in square.STAKES if has >= CAUGHT * stake], default=square.STAKES[0])


def plays(store, dare_id, tg_id) -> bool:
    """Whether this is one of the two people of a finished round."""
    return _other(_row(store, dare_id), person(store, tg_id)) is not None


def secret(store, dare_id) -> tuple:
    """(what the author claims, the way they take). Only for the author."""
    dare = _row(store, dare_id)
    return dare["claim"], dare["real"]


def _own(store, dare_id, tg_id):
    dare = _row(store, dare_id)
    if dare["attacker_id"] != person(store, tg_id):
        raise Refused("square_own")
    if dare["done_at"] is not None:
        raise Refused("dare_over")
    return dare


def pick(store, dare_id, tg_id, claim, honest, now) -> bool:
    """The author says a way, and comes from there or from another one. False: that is settled already."""
    if _own(store, dare_id, tg_id)["state"] != "picking":
        return False
    real = claim if honest else _secret.choice([way for way in WAYS if way != claim])
    _change(store, dare_id, state="open", claim=claim, real=real, ends_at=now + SEAT)
    return True


def cancel(store, dare_id, tg_id, now):
    if _own(store, dare_id, tg_id)["state"] == "guarded":
        raise Refused("square_late")
    _change(store, dare_id, state="cancelled", done_at=now)


def _seat_house(store, dare, now):
    """Nobody came, so the night guard stands somewhere, and the round is over."""
    history = [bool(row[0]) for row in store.all(
        "SELECT claim=real FROM dares WHERE attacker_id=? AND chat=? AND state IN ('passed', 'caught')"
        " ORDER BY id DESC LIMIT ?", dare["attacker_id"], SQUARE, square.REMEMBERS)]
    _change(store, dare["id"], state="guarded", defender_id=house(store),
            guard=square.guess(history, dare["claim"], WAYS, _secret))
    _resolve(store, dare["id"], now)


# ---- taps on a card

def tapped(store, dare_id, chat):
    """Only a tap tells which chat a card is in. In the chat of the earlier card, its rival has a name."""
    dare = _row(store, dare_id)
    if dare["chat"] is not None:
        return
    store.run("UPDATE dares SET chat=? WHERE id=?", chat, dare_id)
    parent = _row(store, dare["parent_id"]) if dare["parent_id"] else None
    name = parent and parent["chat"] == chat and json.loads(parent["names"]).get(str(dare["target_id"]))
    if name:
        _change(store, dare_id, names=_named(dare, dare["target_id"], name))


def _named(dare, person_id, name):
    return json.dumps(json.loads(dare["names"]) | {str(person_id): name or ""})


def _change(store, dare_id, soon=True, **values):
    """Every change of what a card shows gives it a new version. Votes wait for their turn."""
    if soon:
        values |= {"show_at": 0, "tries": 0}
    store.run(f"UPDATE dares SET version=version+1{''.join(f', {key}=?' for key in values)} WHERE id=?",
              *values.values(), dare_id)


def _live(store, dare_id):
    dare = _row(store, dare_id)
    if dare["state"] not in ("open", "guarded"):
        raise Refused("dare_over")
    return dare


def place(store, dare_id, tg_id, name, way, now) -> bool:
    """Put the guard at a way. False: this person already did, and it stays where it is."""
    with store.tx():
        dare, me = _row(store, dare_id), person(store, tg_id)
        if dare["defender_id"] == me:
            return False
        if me == dare["attacker_id"]:
            raise Refused("dare_own")
        if dare["state"] == "guarded":
            raise Refused("dare_taken")
        _live(store, dare_id)
        if dare["target_id"] not in (None, me):
            raise Refused("dare_not_yours")
        store.run("DELETE FROM dare_votes WHERE dare_id=? AND person_id=?", dare_id, me)
        _set_pair(store, me, dare["attacker_id"], flag=0)
        _change(store, dare_id, state="guarded", defender_id=me, guard=way, names=_named(dare, me, clean_name(name)),
                ends_at=now + (SQUARE_VOTING if dare["chat"] == SQUARE else VOTING), parent_id=dare["parent_id"] or _unanswered(store, dare["attacker_id"], me, dare))
        if not dare["crowd"]:
            _resolve(store, dare_id, now)
    return True


def _unanswered(store, loser, winner, dare):
    """The last round that this person lost to the same rival, if this card is the first answer to it.
    So a revenge counts too when somebody sends it without the button."""
    lost = store.one(
        "SELECT id FROM dares WHERE done_at BETWEEN ? AND ? AND ((state='caught' AND attacker_id=? AND defender_id=?)"
        " OR (state='passed' AND defender_id=? AND attacker_id=?)) ORDER BY done_at DESC, id DESC",
        dare["created_at"] - DAY, dare["created_at"], loser, winner, loser, winner)
    if lost and not store.one("SELECT 1 FROM dares WHERE parent_id=? AND attacker_id=?", lost["id"], loser):
        return lost["id"]
    return None


def vote(store, dare_id, person_id, honest):
    dare = _live(store, dare_id)
    if person_id in (dare["attacker_id"], dare["defender_id"]):
        raise Refused("dare_vote")
    changed = store.run("INSERT INTO dare_votes(dare_id, person_id, honest) VALUES(?,?,?) ON CONFLICT DO UPDATE"
                        " SET honest=excluded.honest WHERE honest!=excluded.honest", dare_id, person_id, int(honest))
    if changed.rowcount:
        _change(store, dare_id, soon=False)


def flag(store, dare_id, tg_id, name, now):
    """The white flag. Before the result it ends the round, after it the quarrel."""
    with store.tx():
        dare, me = _row(store, dare_id), person(store, tg_id)
        rival = dare["defender_id"] or dare["target_id"]
        if me not in (dare["attacker_id"], rival):
            raise Refused("dare_flag")
        if dare["state"] in ("expired", "cancelled"):
            raise Refused("dare_over")
        if rival:
            _set_pair(store, me, dare["attacker_id"] if me == rival else rival, flag=1)
        if dare["flag_id"] or dare["names"] == "{}":  # an old card is not shown any more
            return
        ended = {"state": "peace", "done_at": now} if dare["done_at"] is None else {}
        _change(store, dare_id, flag_id=me, names=_named(dare, me, clean_name(name)), **ended)


# ---- the clock

def due(store, now) -> list:
    return [row["id"] for row in store.all(
        "SELECT id FROM dares WHERE done_at IS NULL AND ends_at<=? ORDER BY ends_at, id", now)]


def close(store, dare_id, now):
    """The time to choose, to sit down or to vote is over."""
    dare = _row(store, dare_id)
    if dare["ends_at"] > now or dare["done_at"] is not None:
        return
    with store.tx():
        if dare["state"] == "guarded":
            _resolve(store, dare_id, now)
        elif dare["state"] == "picking":
            _change(store, dare_id, state="cancelled", done_at=now)
        elif dare["chat"] == SQUARE:
            _seat_house(store, dare, now)
        else:
            _change(store, dare_id, state="expired", done_at=now)


def _resolve(store, dare_id, now):
    dare = _row(store, dare_id)
    attacker, rival = dare["attacker_id"], dare["defender_id"]
    caught = dare["guard"] == dare["real"]
    winner, loser, points = (rival, attacker, CAUGHT) if caught else (attacker, rival, PASSED)
    points *= dare["stake"]
    daily = SQUARE_DAILY if dare["chat"] == SQUARE else DAILY
    moved = max(0, min(points, crew(store, loser, now), daily - _taken(store, winner, loser, now)))
    if rival == house(store):  # he takes nothing, and pays from nowhere: not more, or a bot would feed the players
        moved = 0 if caught or _taken(store, attacker, rival, now) else HOUSE_PAYS
        add_crew(store, attacker, moved, now)
    else:
        add_crew(store, winner, moved, now)
        add_crew(store, loser, -moved, now)
    _set_pair(store, winner, loser, points=points)
    after = {"score": _pair(store, attacker, rival)[:2], "honor": [crew(store, attacker, now), crew(store, rival, now)]}
    _change(store, dare_id, state="caught" if caught else "passed", done_at=now, moved=moved, after=json.dumps(after))


def wait_for_taps(store, now):
    """After a restart or an outage: Telegram kept the taps on open cards and brings them now."""
    store.run("UPDATE dares SET ends_at=? WHERE done_at IS NULL AND state!='guarded' AND ends_at<?",
              now + TAPS_WAIT, now + TAPS_WAIT)


def forget(store, now):
    """Delete the names of cards that ended two days ago, and old hands."""
    store.run("UPDATE dares SET names='{}' WHERE done_at<=? AND names!='{}'", now - FORGET)
    store.run("DELETE FROM dare_hands WHERE created_at<=?", now - FORGET)


def leave(store, tg_id, now):
    """This person deletes the account. Cards in the chats lose the name, open ones end without points,
    and nobody can send a revenge to somebody who is not there."""
    row = store.one("SELECT id FROM dare_people WHERE tg_id=?", tg_id)
    if not row:
        return
    me = row["id"]
    for dare in store.all("SELECT * FROM dares WHERE ? IN (attacker_id, defender_id, target_id) AND names!='{}'", me):
        ended = {"state": "peace", "done_at": now, "flag_id": me} if dare["done_at"] is None else {}
        _change(store, dare["id"], names=_named(dare, me, ""), **ended)
    for pair in store.all("SELECT a_id, b_id FROM dare_pairs WHERE ? IN (a_id, b_id)", me):
        _set_pair(store, me, pair["b_id"] if pair["a_id"] == me else pair["a_id"], flag=1)
    store.run("DELETE FROM dare_hands WHERE ? IN (person_id, target_id)", me)
    store.run("UPDATE dare_people SET tg_id=-id, honor=0, nudged=0 WHERE id=?", me)


# ---- what the card shows

def past(store, person_id) -> tuple:
    """(finished cards of this attacker, how many of their claims were true)"""
    return tuple(store.one("SELECT COUNT(*), COALESCE(SUM(claim=real), 0) FROM dares WHERE attacker_id=?"
                           " AND state IN ('passed', 'caught')", person_id))


def preview(store, hand, row) -> Card:
    """The card of a row in the list, before anybody sent it."""
    return Card(id=0, state="open", attacker=hand.name, rival=None, claim=row.claim, real=None, guard=None,
                line=hand.line, crowd=hand.crowd, targeted=hand.targeted, votes=(0, 0), past=past(store, hand.person_id),
                score=None, crew=None, moved=0, flagged=None, version=0)


def inline_id(store, dare_id) -> str:
    return _row(store, dare_id)["inline_id"]


def guard(store, dare_id) -> str:
    """Where the guard stands. Only for the one who put it there."""
    return _row(store, dare_id)["guard"]


def card(store, dare_id) -> Card:
    dare = _row(store, dare_id)
    names = json.loads(dare["names"])
    rival = dare["defender_id"] or dare["target_id"]
    over = dare["state"] in ("passed", "caught")
    after = json.loads(dare["after"]) if dare["after"] else {}
    votes = dict(store.all("SELECT honest, COUNT(*) FROM dare_votes WHERE dare_id=? GROUP BY honest", dare_id))
    score = after.get("score") or (_pair(store, dare["attacker_id"], rival)[:2] if rival else None)
    return Card(
        id=dare_id, state=dare["state"], attacker=names.get(str(dare["attacker_id"])) or None,
        rival=names.get(str(rival)) or None, claim=dare["claim"], real=dare["real"] if over else None,
        guard=dare["guard"] if over else None, line=dare["line"], crowd=bool(dare["crowd"]),
        targeted=dare["target_id"] is not None, votes=(votes.get(1, 0), votes.get(0, 0)), past=past(store, dare["attacker_id"]),
        score=tuple(score) if score else None, crew=tuple(after["honor"]) if after else None, moved=dare["moved"],
        flagged=(names.get(str(dare["flag_id"])) or "") if dare["flag_id"] else None, version=dare["version"],
        stake=dare["stake"], square=dare["chat"] == SQUARE, house=dare["defender_id"] == house(store),
        message_id=dare["message_id"], pictured=bool(dare["pictured"]))


def waiting(store, now) -> list:
    """The cards in the chats that are out of date and whose turn it is."""
    return [row["id"] for row in store.all(
        "SELECT id FROM dares WHERE shown<version AND show_at<=? AND tries<? AND names!='{}'"
        " AND (chat IS NOT ? OR message_id IS NOT NULL) ORDER BY show_at, id", now, TRIES, SQUARE)]


def only_votes(store, dare_id) -> bool:
    """Whether nothing but the count of the votes is new on this card. The result shows them anyway."""
    dare = _row(store, dare_id)
    return dare["show_at"] > 0 and dare["tries"] == 0 and dare["done_at"] is None


def showing(store, dare_id, now):
    """An edit is on its way. A change that cannot wait sets `show_at` to 0 again, so `shown` can tell."""
    store.run("UPDATE dares SET show_at=? WHERE id=?", now + VOTES_EVERY, dare_id)


def shown(store, dare_id, version, arrived, now):
    """How an edit ended. The card may have changed in the meantime: then it waits again, or is next at once."""
    if arrived:
        store.run("UPDATE dares SET shown=?, tries=0, show_at=CASE WHEN show_at=0 AND version>? THEN 0 ELSE ? END"
                  " WHERE id=?", version, version, now + VOTES_EVERY, dare_id)
    else:
        store.run("UPDATE dares SET tries=tries+1, show_at=?+?*(1<<(tries+1)) WHERE id=? AND NOT"
                  " (show_at=0 AND version>?)", now, RETRY, dare_id, version)


# ---- a private word for a caught attacker

def to_nudge(store, now) -> list:
    """(Telegram id, card) of the attackers who should hear now that it is their turn. An edit tells
    nobody, so without this they would not know. It is noted before the message, so nobody gets two."""
    if not AWAKE[0] <= (now + TEHRAN) % DAY // 3600 < AWAKE[1]:
        return []
    today, found = int(now // DAY), []
    rows = store.all(
        "SELECT dares.id, dare_people.id AS person, dare_people.tg_id, defender_id FROM dares"
        " JOIN dare_people ON dare_people.id=attacker_id JOIN players ON players.tg_id=dare_people.tg_id"
        " LEFT JOIN guards ON guards.player_id=players.id"
        " WHERE done_at>? AND done_at<=? AND state='caught' AND dares.chat IS NOT ? AND dares.nudged=0 AND dare_people.nudged<?"
        " AND players.dm=1 AND players.banned=0 AND COALESCE(guards.quiet, 0)=0"
        " AND NOT EXISTS(SELECT 1 FROM dares AS newer WHERE newer.attacker_id=dares.attacker_id"
        "                AND newer.created_at>dares.done_at) ORDER BY done_at DESC, dares.id DESC",
        now - DAY, now - NUDGE_AFTER, SQUARE, today)
    with store.tx():
        for row in rows:
            store.run("UPDATE dares SET nudged=1 WHERE id=?", row["id"])
            if any(_pair(store, row["person"], row["defender_id"])[2:]) or row["tg_id"] in [tg_id for tg_id, _ in found]:
                continue
            store.run("UPDATE dare_people SET nudged=? WHERE id=?", today, row["person"])
            found.append((row["tg_id"], row["id"]))
    return found


# ---- the measure

def rate(store, now) -> tuple | None:
    """(percent, cards): how many finished cards got a revenge from the loser within a day.
    Only cards whose day is over count."""
    cards, revenges = store.one(
        "SELECT COUNT(*), COUNT(CASE WHEN EXISTS(SELECT 1 FROM dares AS next WHERE next.parent_id=dares.id"
        "  AND +next.attacker_id=CASE dares.state WHEN 'caught' THEN dares.attacker_id ELSE dares.defender_id END"
        "  AND next.created_at<=dares.done_at+?) THEN 1 END)"
        " FROM dares WHERE state IN ('passed', 'caught') AND done_at+?<=? AND defender_id!=?", DAY, DAY, now, house(store))
    return (round(100 * revenges / cards), cards) if cards else None


def numbers(store) -> dict:
    cards, finished = store.one("SELECT COUNT(*), COUNT(CASE WHEN state IN ('passed', 'caught') THEN 1 END) FROM dares")
    people = store.one("SELECT COUNT(*) FROM (SELECT attacker_id FROM dares UNION SELECT defender_id FROM dares"
                       " WHERE defender_id!=? UNION SELECT person_id FROM dare_votes)", house(store))[0]
    return {"cards": cards, "finished": finished, "people": people}
