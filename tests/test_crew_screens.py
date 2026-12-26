"""The crew as a player sees it: the way out of jail, the scout on the card of a job, and a screen of its own."""

import asyncio

import pytest

from fakes import Dice
from hergomesh import stats
from hergomesh.bot import texts as words
from hergomesh.bot.messages import Edit
from hergomesh.game import crew, dares, leave, operations as ops
from test_buttons import prisoner
from test_dare_cards import NIMA, SARA
from test_screens import ME, job, last_buttons, me, tap, town_with
from test_square_cards import Plaza


def count(town, tg_id=20):
    return crew.count(town.store, town.player(tg_id)["id"], town.now)


def lose(town, tg_id, how_many):
    dares.add_crew(town.store, dares.person(town.store, tg_id), -how_many, town.now)


def tire(town, tg_id):
    """Three jobs today."""
    town.store.db.executemany("INSERT INTO crew_jobs(player_id, kind, at) VALUES(?,'free',?)",
                              [(town.player(tg_id)["id"], town.now)] * crew.A_DAY)


def known(town):
    return sum(map(len, (job(town).seen, job(town).found, job(town).hints)))


def scout(town):
    """The button that the card shows now."""
    return f"crewlook:{job(town).id}:{known(town)}"


def twice(town, tg_id, data):
    """Two taps at the same moment. Returns what the popups say."""
    async def both():
        popups = await asyncio.gather(*(town.app.callback(tg_id, tg_id, data, 7) for _ in range(2)))
        for popup in popups:
            if popup.after:
                await popup.after
        return sorted(popup.text for popup in popups)
    return asyncio.run(both())


# ---- jail

def test_a_prisoner_gets_out_with_one_tap():
    town = prisoner()
    town.dm(20, words.KEY_ME)
    assert "crewfree" in town.buttons(town.sent[-1])
    town.tap(20, "crewfree", chat=20)
    assert town.player(20)["jail_until"] <= town.now and town.sent[-1].text == words.crew_freed(9)
    assert town.buttons(town.sent[-1]) == ["jobs"] and "۹ تا" in words.crew_freed(9)


@pytest.mark.parametrize("text", [words.KEY_JOBS, words.KEY_ME, "/plan I rob the bank"])
def test_the_way_out_stays_after_a_failed_escape(text):
    town = prisoner()
    town.app.rng = Dice(1)
    town.tap(20, "escape", chat=20)
    town.dm(20, text)
    assert "escape" not in town.buttons(town.sent[-1]) and "crewfree" in town.buttons(town.sent[-1])


@pytest.mark.parametrize("stop", [lambda town: lose(town, 20, 10), lambda town: tire(town, 20)])
def test_who_has_nobody_to_send_is_not_offered_it(stop):
    town = prisoner()
    stop(town)
    town.dm(20, words.KEY_ME)
    assert "crewfree" not in town.buttons(town.sent[-1]) and "escape" in town.buttons(town.sent[-1])
    assert town.tap(20, "crewfree", chat=20) in (words.REFUSED["crew_none"], words.REFUSED["crew_tired"])
    assert town.player(20)["jail_until"] > town.now


def test_an_old_button_after_a_bail_costs_nothing():
    town = prisoner()
    town.store.run("UPDATE players SET jail_until=0")
    assert town.tap(20, "crewfree", chat=20) == words.REFUSED["free"] and count(town) == 10


def test_two_taps_at_once_send_one():
    town = prisoner()
    assert twice(town, 20, "crewfree") == sorted(["", words.REFUSED["free"]]) and count(town) == 9


def test_a_crew_goes_in_while_the_dice_of_the_escape_roll():
    town = prisoner()

    async def both():
        escape = await town.app.callback(20, 20, "escape", 7)
        await (await town.app.callback(20, 20, "crewfree", 7)).after
        await escape.after
    asyncio.run(both())
    assert count(town) == 9 and town.player(20)["jail_until"] <= town.now
    assert town.sent[-1].text == words.REFUSED["free"]


# ---- the card of a job

def test_the_card_of_a_job_offers_a_scout_who_surely_finds_something():
    town = town_with()
    tap(town, "card")
    rows = [[b.data for b in row] for row in town.sent[-1].buttons]
    assert rows[rows.index(["scout", "gym"]) + 1] == [scout(town)]
    town.app.rng, energy, seen = Dice(1), town.store.energy(me(town)["id"], town.now), len(job(town).seen)
    assert tap(town, scout(town), message_id=7) == ""
    card = town.sent[-1]
    assert isinstance(card, Edit) and card.message_id == 7 and "🧌 نوچه‌ت رفت و با خبر برگشت" in card.text
    assert town.rolled == [] and town.store.energy(me(town)["id"], town.now) == energy
    assert len(job(town).seen) == seen + 1 and count(town, ME) == 9 and scout(town) in last_buttons(town)


@pytest.mark.parametrize("why, code", [("no crew", "crew_none"), ("three jobs today", "crew_tired"),
                                       ("nothing left", "nothing_left"), ("jail", "jail")])
def test_the_card_offers_no_scout_who_could_not_go(why, code):
    town = town_with()
    if why == "no crew":
        lose(town, ME, 10)
    elif why == "three jobs today":
        tire(town, ME)
    elif why == "jail":
        town.store.run("UPDATE players SET jail_until=?", town.now + 900)
    else:
        while crew.may_look(town.store, me(town)["id"], town.now):
            ops.overhear(town.store, me(town)["id"], town.now)
    before = count(town, ME)
    tap(town, "card")
    assert scout(town) not in last_buttons(town) and "scout" in last_buttons(town)
    assert tap(town, scout(town)) == words.REFUSED[code] and count(town, ME) == before


def test_two_taps_at_once_send_one_scout():
    town = town_with()
    before = known(town)
    assert twice(town, ME, scout(town)) == ["", words.REFUSED["crew_gone"]]
    assert count(town, ME) == 9 and known(town) == before + 1


def test_no_scout_while_the_referee_reads_a_plan():
    town = town_with()
    town.store.busy.add(me(town)["id"])
    assert tap(town, scout(town)) == words.REFUSED["busy"] and count(town, ME) == 10


# ---- the screen

def test_me_shows_the_number_and_leads_to_the_screen():
    town = town_with()
    town.dm(ME, words.KEY_ME)
    assert "🧌 نوچه: ۱۰" in town.sent[-1].text and "crew" in last_buttons(town)
    tap(town, "crew")
    assert town.sent[-1].text == words.crew_screen(10, 3) and last_buttons(town) == [scout(town)]


@pytest.mark.parametrize("have, left, line", [
    (12, 3, "امروز ۳ تا کار دیگه"), (12, 0, "۳:۳۰ صبح"), (1, 3, "امروز یه کار دیگه"), (0, 3, "هیچ نوچه‌ای نداری"),
    (0, 0, "هیچ نوچه‌ای نداری")])
def test_the_screen_says_what_is_possible_today(have, left, line):
    text = words.crew_screen(have, left)
    assert line in text and "کُری" in text and "شنبه" in text
    assert ("امروز" in text) is (have > 0)


def test_the_screen_has_the_way_out_of_jail():
    town = prisoner()
    town.tap(20, "crew", chat=20)
    assert town.buttons(town.sent[-1]) == ["crewfree"]


def test_the_screen_leads_to_the_next_duel_and_to_the_city():
    town = prisoner()
    town.store.run("UPDATE players SET jail_until=0")
    town.app.inline = True
    town.dm(20, "/start crew")
    buttons = [b for row in town.sent[-1].buttons for b in row]
    assert [(b.data, b.query) for b in buttons] == [("jobs", None), (None, "")]


def test_who_comes_from_a_card_meets_the_city_and_finds_what_they_won():
    place = Plaza()
    place.open(NIMA, "کُری ۲", "p4")
    place.push(SARA, place.wrong())
    place.tick(after=30)
    assert place.player(NIMA) is None and place.crew(NIMA) == 12
    before = len(place.sent)
    place.dm(NIMA, "/start crew")
    first, screen = place.sent[before:]
    assert first.text == words.arrival(place.player(NIMA)["nickname"]) and first.keys
    assert screen.text == words.crew_screen(12, 3) and "jobs" in place.buttons(screen)
    assert place.store.meta_get("invited") == "1"
    place.dm(NIMA, "/start crew")
    assert place.store.meta_get("invited") == "1" and place.sent[-1].text == screen.text


@pytest.mark.parametrize("who", ["banned", "left"])
def test_who_may_not_play_gets_no_screen(who):
    town = prisoner()
    if who == "banned":
        town.store.run("UPDATE players SET banned=1")
    else:
        leave.go(town.store, town.player(20)["id"], town.now, "کسی", "یکی")
    before = len(town.sent)
    town.dm(20, "/start crew")
    town.tap(20, "crew", chat=20)
    town.tap(20, "crewfree", chat=20)
    assert not any("🧌" in message.text for message in town.sent[before:])


def test_the_buttons_are_private():
    town = prisoner()
    for data in ("crew", "crewfree", "crewlook:1:1"):
        assert town.tap(20, data) == words.BAD_BUTTON
    assert count(town) == 10


# ---- the owner's numbers and what we say about a player

def test_the_owner_sees_what_the_crew_does():
    town = town_with()
    tap(town, scout(town))
    numbers = stats.report(town.store, town.now)
    assert numbers["crew_jobs"] == {"free": 0, "look": 1, "used": None} and numbers["crew"] == 0
    assert "🧌 نوچه‌ها در ۷ روز: ۰ بار زندان، ۱ بار شناسایی." in words.stats(numbers)
    del numbers["crew_jobs"]
    assert "نوچه" not in words.stats(numbers)


def test_the_player_hears_that_the_crew_is_kept_and_deleted():
    assert "نوچه‌هات" in words.PRIVACY and "نوچه‌هات" in words.leave_ask(7, False)


def test_a_job_that_only_the_crew_worked_on_has_begun():
    town = town_with()
    assert stats.report(town.store, town.now)["jobs"] == (0, 0)  # only looked
    tap(town, scout(town))
    assert stats.report(town.store, town.now)["jobs"] == (1, 0)


# ---- words that are true in every state

def test_the_refusal_in_jail_names_the_way_out_with_the_crew():
    assert "نوچه" in words.REFUSED["jail"] and len(words.REFUSED["jail"]) <= 200


@pytest.mark.parametrize("have, line", [(10, "۹ تا نوچه مونده."), (1, "دیگه نوچه‌ای نمونده.")])
@pytest.mark.parametrize("work", ["jail", "scout"])
def test_a_job_of_the_crew_says_how_many_are_left(have, line, work):
    town = town_with()
    lose(town, ME, 10 - have)
    if work == "jail":
        town.store.run("UPDATE players SET jail_until=?", town.now + 900)
        tap(town, "crewfree")
    else:
        tap(town, scout(town))
    assert line in town.sent[-1].text and "۰ تا نوچه" not in town.sent[-1].text
