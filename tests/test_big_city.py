"""The tables of a city that is played for months. What the bot asks at every tick and every tap must not
read all of them: on 2026-12-25 the load script measured pauses of a second for everybody."""

import re

import pytest

from hergomesh.game import dares, fights, offices, plans, square
from test_controller import DAY, Town

# These grow with every move of every player.
GROWING = {"actions", "jobs", "events", "event_members", "votes", "fights", "dares", "dare_votes", "seen",
           "daily", "daily_missions", "bounties", "posts", "shares", "reports", "crew_jobs"}
MORNING = 20_810 * DAY + 30_000.0


def scans(store, work) -> set:
    """The statements in this work that read a whole table that grows."""
    asked = []
    store.db.set_trace_callback(asked.append)
    try:
        work()
    finally:
        store.db.set_trace_callback(None)
    found = set()
    for sql in dict.fromkeys(asked):
        if not re.match(r"\s*(SELECT|UPDATE|DELETE)", sql):
            continue
        plan = [row["detail"] for row in store.all(f"EXPLAIN QUERY PLAN {sql}")]
        names = dict(re.findall(r"(?:FROM|JOIN|UPDATE)\s+(\w+)(?:\s+(?:AS\s+)?(\w+))?", sql))
        tables = set(names) | {alias for name, alias in names.items() if name in GROWING}
        for step in plan:
            whole = re.match(r"SCAN (\w+)(?! USING (?:COVERING )?INDEX \w*(?:open|waiting|state))", step)
            if whole and whole[1] in tables and (whole[1] in GROWING or any(
                    alias == whole[1] and name in GROWING for name, alias in names.items())):
                found.add(f"{step}: {sql[:160]}")
    return found


@pytest.fixture
def town():
    town = Town(start=MORNING)
    for tg_id in (1, 2, 3):
        town.group(tg_id, "/here")
        town.dm(tg_id, "/start")
        town.job(tg_id)
    town.store.run("UPDATE players SET protected_until=0, jail_until=0, hospital_until=0, energy=10, coins=5000")
    return town


def test_a_tick_reads_only_what_is_open(town):
    town.group(1, "/heist")
    fights.begin(town.store, 1, 2, "prank", ("a", "b"), 3, town.now)
    town.tick(after=3)  # the first tick of a day does more
    assert scans(town.store, lambda: town.tick(after=3)) == set()


@pytest.mark.parametrize("text", ["/me", "/people", "/plan", "/daily", "/missions", "/case", "/top", "/start", "/paper"])
def test_a_command_does_not_read_the_history_of_the_city(town, text):
    assert scans(town.store, lambda: town.dm(1, text)) == set()


def test_playing_does_not_read_the_history_of_the_city(town):
    store, now = town.store, town.now
    scene = store.one("SELECT MIN(id) FROM scenes")[0]

    def play():
        town.tap(1, f"scene:{scene}", chat=1)
        for data in ("scout", "gym", "shop", "go"):
            town.tap(1, data, chat=1)
        town.tap(2, "who:3", chat=2)
        plans.place_bounty(store, 2, store.player(3)["nickname"], 100, now)
        town.tap(2, "rob:3", chat=2)
        offices.take(store, 2, offices.listed(store, store.player(2)["neighborhood_id"], now)[0][0], now)
        action = store.one("SELECT id FROM actions WHERE target_id=3 LIMIT 1")
        town.tap(3, f"sue:{action[0]}", chat=3)
        town.tap(3, f"report:{action[0]}", chat=3)
        hand = dares.offer(store, 1, "Ali", "group", None, now)
        dares.place(store, dares.played(store, "x", hand.token, 0, now), 2, "Sara", "door", now)

    assert scans(store, play) == set()


def test_the_square_does_not_read_the_history_of_the_city(town):
    store, now = town.store, town.now

    def play():
        dare = dares.open_square(store, 1, "Ali", 1, now)
        dares.posted(store, dare, 5, False)
        dares.pick(store, dare, 1, "door", True, now)
        dares.close(store, dare, now + dares.SEAT)
        dares.due(store, now)
        dares.live(store)
        dares.wait_for_taps(store, now)
        square.night(store, int(now // DAY))

    assert scans(store, play) == set()


def test_the_old_database_gets_the_indexes_too(tmp_path):
    from hergomesh.store import Store
    path = str(tmp_path / "city.db")
    old = Store(path)
    for (name,) in old.all("SELECT name FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%'"):
        old.run(f"DROP INDEX {name}")
    old.new_event("case", 1, "done", 0, 0, {"action": 5})
    old.db.close()
    assert Store(path).one("SELECT 1 FROM sqlite_master WHERE name='events_open'")
