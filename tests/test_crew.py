"""What a crew does in the city: one goes to jail instead of the player, or scouts for the open job. Rules only."""

import pytest

from hergomesh.game import crew, dares, leave, offices, operations as ops
from test_operations import NOW, refused, world_with_job

DAY = 86400
TOMORROW = (NOW // DAY + 1) * DAY  # midnight UTC


class City:
    """One player with an open job, and what can happen to them."""

    def __init__(self):
        self.store, self.me = world_with_job()

    def player(self):
        return self.store.player(self.me)

    def jail(self, at=NOW):
        self.store.run("UPDATE players SET jail_until=? WHERE id=?", at + 900, self.me)

    def has(self, now=NOW):
        """(the crew, the jobs that are left today)"""
        return crew.count(self.store, self.me, now), crew.jobs_left(self.store, self.me, now)

    def lose(self, count):
        dares.add_crew(self.store, dares.person(self.store, self.player()["tg_id"]), -count, NOW)

    def known(self):
        job = ops.current(self.store, self.me, NOW)
        return len(job.seen) + len(job.found) + len(job.hints)

    def nothing_left(self):
        while crew.may_look(self.store, self.me, NOW):
            ops.overhear(self.store, self.me, NOW)

    def no_job(self):
        ops.drop(self.store, self.me, NOW)

    def in_chase(self):
        self.store.run("UPDATE jobs SET state='chase', ends_at=?", NOW + 600)

    def in_raid(self):
        holder = self.store.create_player(2, "Dog", now=0)["id"]
        offices.begin_raid(self.store, ops.current(self.store, self.me, NOW), {"player_id": holder}, {}, NOW)

    def hospital(self):
        self.store.run("UPDATE players SET hospital_until=?", NOW + 900)

    def banned(self):
        self.store.run("UPDATE players SET banned=1")


@pytest.fixture
def city():
    return City()


def test_one_of_the_crew_goes_to_jail_instead(city):
    city.jail()
    crew.free(city.store, city.me, NOW)
    assert city.player()["jail_until"] <= NOW and city.has() == (9, 2)


def test_a_scout_finds_the_next_thing_without_energy(city):
    before, energy = city.known(), city.store.energy(city.me, NOW)
    lead = crew.look(city.store, city.me, NOW)
    assert lead.text and city.known() == before + 1 and city.has() == (9, 2)
    assert city.store.energy(city.me, NOW) == energy


def test_a_day_has_three_jobs_of_both_kinds_together(city):
    crew.look(city.store, city.me, NOW)
    for _ in range(2):
        city.jail()
        crew.free(city.store, city.me, NOW)
    city.jail()
    refused("crew_tired", crew.free, city.store, city.me, NOW)
    assert city.player()["jail_until"] > NOW and city.has() == (7, 0)
    city.jail(TOMORROW)
    refused("crew_tired", crew.free, city.store, city.me, TOMORROW - 1)
    crew.free(city.store, city.me, TOMORROW)
    assert city.has(TOMORROW) == (6, 2)


def test_a_day_is_counted_for_each_player(city):
    for _ in range(3):
        crew.look(city.store, city.me, NOW)
    other = city.store.create_player(2, "Dog", now=0)["id"]
    assert crew.jobs_left(city.store, other, NOW) == 3 and crew.jobs_left(city.store, city.me, NOW) == 0


def test_without_a_crew_nothing_happens(city):
    city.lose(10)
    assert not crew.may_look(city.store, city.me, NOW)
    refused("crew_none", crew.look, city.store, city.me, NOW)
    city.jail()
    refused("crew_none", crew.free, city.store, city.me, NOW)
    assert city.player()["jail_until"] > NOW and city.has() == (0, 3)


@pytest.mark.parametrize("code", ["nothing_left", "no_job", "in_chase", "in_raid", "jail", "hospital", "banned"])
def test_a_scout_who_cannot_go_costs_nothing(city, code):
    getattr(city, code)()
    before = city.has()
    assert before == (10, 3) and not crew.may_look(city.store, city.me, NOW)
    refused(code, crew.look, city.store, city.me, NOW)
    assert city.has() == before


def test_who_is_free_already_loses_nobody(city):
    refused("free", crew.free, city.store, city.me, NOW)
    city.jail()
    crew.free(city.store, city.me, NOW)
    refused("free", crew.free, city.store, city.me, NOW)
    assert city.has() == (9, 2)


def test_who_is_banned_sends_nobody(city):
    city.jail()
    city.banned()
    refused("banned", crew.free, city.store, city.me, NOW)
    assert city.has() == (10, 3)


def test_looking_whether_a_scout_may_go_changes_nothing(city):
    before = list(city.store.db.iterdump())
    assert crew.may_look(city.store, city.me, NOW) and city.has() == (10, 3)
    assert list(city.store.db.iterdump()) == before


@pytest.mark.parametrize("job", ["free", "look"])
def test_a_failure_in_the_middle_changes_nothing(city, monkeypatch, job):
    if job == "free":
        city.jail()
    before = list(city.store.db.iterdump())

    def boom(*_):
        raise RuntimeError
    monkeypatch.setattr(dares, "add_crew", boom)
    with pytest.raises(RuntimeError):
        getattr(crew, job)(city.store, city.me, NOW)
    kept = [line for line in city.store.db.iterdump() if "dare_people" not in line]
    assert kept == [line for line in before if "dare_people" not in line]


def test_the_crew_that_was_won_before_the_first_visit_is_there():
    city = City()
    dares.add_crew(city.store, dares.person(city.store, 77), 4, NOW)
    new = city.store.create_player(77, "Fox", now=NOW)["id"]
    assert crew.count(city.store, new, NOW) == 14


def test_leaving_deletes_the_jobs(city):
    crew.look(city.store, city.me, NOW)
    leave.go(city.store, city.me, NOW, "g", "s")
    assert city.store.one("SELECT COUNT(*) FROM crew_jobs")[0] == 0


def test_the_week_counts_who_finished_a_round_and_used_a_crew(city):
    """Three people finish rounds, one of them only against the night guard. One of them plays in the city."""
    store, tg_id = city.store, city.player()["tg_id"]
    nobody = {"free": 0, "look": 0, "used": None}
    assert crew.week(store, NOW) == nobody

    def rounds(one, two, times=1):
        for _ in range(times):
            store.run("INSERT INTO dares(inline_id, state, attacker_id, defender_id, claim, real, line, crowd, chat, names,"
                      " created_at, ends_at, done_at) VALUES(?,'passed',?,?,'door','door',0,1,'group','{}',?,?,?)",
                      f"i{store.one('SELECT COUNT(*) FROM dares')[0]}", one, two, NOW, NOW, NOW)
    me, friend, alone = (dares.person(store, who) for who in (tg_id, 902, 903))
    rounds(me, friend, 2)
    rounds(alone, dares.house(store))
    crew.look(store, city.me, NOW)
    city.jail()
    crew.free(store, city.me, NOW)
    other = store.create_player(904, "Dog", now=0)["id"]  # uses a crew without a round
    store.run("INSERT INTO crew_jobs(player_id, kind, at) VALUES(?,'free',?)", other, NOW)
    assert crew.week(store, NOW) == {"free": 2, "look": 1, "used": (33, 3)}
    assert crew.week(store, NOW + 8 * DAY) == nobody
