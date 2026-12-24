"""Players who are the bank manager, and what happens when somebody robs their bank."""

import json

import pytest

from fakes import Dice
from hergomesh.bot import texts as words
from hergomesh.game import body, offices, operations as ops, places, seeds, world
from hergomesh.game.rules import fa
from hergomesh.store import CENTER_ID
from hergomesh.web.state import picture
from test_controller import GROUP, Town
from test_operations import BANK, DAY, NOW, ready, ref, refused, scene_id
from test_places import KEY, city, newcomer, secrets
from test_screens import ME, equip, tap, town_with

BOSS = 30


def bank_of(store, tg_id=1, hood=CENTER_ID, now=NOW):
    boss = newcomer(store, tg_id, hood)
    offices.take(store, boss, scene_id(store), now)
    return boss


def coins(store, player_id):
    return store.player(player_id)["coins"]


# ---- the weakness of a player

def test_a_weakness_stays_until_it_is_used():
    store = city()
    me = newcomer(store, 1)
    first = body.weakness(store, me)
    assert first in seeds.WEAKNESSES and body.weakness(store, me) == first
    body.new_weakness(store, me)
    assert body.weakness(store, me) != first


def test_the_list_of_weaknesses_never_ends():
    store = city()
    me = newcomer(store, 1)
    for _ in range(2 * len(seeds.WEAKNESSES)):
        body.new_weakness(store, me)
        assert body.weakness(store, me) in seeds.WEAKNESSES
    assert len(set(seeds.WEAKNESSES)) == len(seeds.WEAKNESSES) >= 30


# ---- taking an office

def test_an_office_costs_coins_and_lasts_a_week():
    store = city()
    boss = bank_of(store)
    assert coins(store, boss) == 5000 - offices.PRICE
    held = offices.holder(store, scene_id(store), CENTER_ID, NOW)
    assert held["player_id"] == boss
    assert offices.holder(store, scene_id(store), CENTER_ID, NOW + 7 * DAY) is None


def test_what_cannot_be_taken():
    store = city()
    boss, other = bank_of(store), newcomer(store, 2)
    refused("office_taken", offices.take, store, other, scene_id(store), NOW)
    refused("office_have", offices.take, store, boss, scene_id(store, "بردن الماس آبی موزه"), NOW)
    refused("no_office", offices.take, store, other, scene_id(store, "دزدیدن مرغ همسایه"), NOW)
    store.run("UPDATE players SET coins=10 WHERE id=?", other)
    refused("no_coins", offices.take, store, other, scene_id(store, "بردن الماس آبی موزه"), NOW)
    assert offices.mine(store, other, NOW) is None


def test_every_neighborhood_has_its_own_manager():
    store = city()
    there = store.neighborhood_for_chat(-1)["id"]
    first, second = bank_of(store, 1), bank_of(store, 2, there)
    assert offices.holder(store, scene_id(store), CENTER_ID, NOW)["player_id"] == first
    assert offices.holder(store, scene_id(store), there, NOW)["player_id"] == second


def test_the_pay_comes_once_for_each_day_and_ends_with_the_term():
    store = city()
    boss = bank_of(store)
    before = coins(store, boss)
    for moment in (NOW, NOW + DAY - 1, NOW + DAY, NOW + DAY + 5, NOW + DAY + 9):
        offices.payday(store, moment)
    assert coins(store, boss) == before + offices.PAY
    ended = offices.payday(store, NOW + 30 * DAY)  # the bot was away
    assert coins(store, boss) == before + 7 * offices.PAY and [row["player_id"] for row in ended] == [boss]
    assert offices.payday(store, NOW + 31 * DAY) == [] and coins(store, boss) == before + 7 * offices.PAY


def test_nobody_robs_their_own_bank():
    store = city()
    refused("own_office", ops.start, store, bank_of(store), scene_id(store), NOW)


# ---- the holder stands in the scene

def test_the_card_shows_the_holder_with_their_own_weakness():
    store = city()
    boss, thief = bank_of(store), newcomer(store, 2)
    card = ops.start(store, thief, scene_id(store), NOW).card
    nick = store.player(boss)["nickname"]
    assert (card["who"]["name"], card["who"]["role"]) == (nick, "رئیس بانک")
    assert nick in card["obstacles"][KEY]["name"]
    assert secrets(card, KEY) == [f"{nick} {body.weakness(store, boss)}"]
    assert "آقای وسواسی" not in json.dumps(card["obstacles"], ensure_ascii=False)
    assert places.card(store, scene_id(store), CENTER_ID, NOW)["who"]["name"] == "آقای وسواسی"


@pytest.mark.parametrize("title", [s["title"] for s in seeds.SCENES if s.get("who", {}).get("office")])
def test_every_office_has_a_place_for_the_weakness(title):
    store = city()
    boss = newcomer(store, 1)
    offices.take(store, boss, scene_id(store, title), NOW)
    for _ in range(5):
        card = offices.card(store, scene_id(store, title), CENTER_ID, NOW)
        found = [i for i in range(len(card["obstacles"]))
                 if any(body.weakness(store, boss) in text for text in secrets(card, i))]
        assert len(found) == 1 and not world.trained(card["obstacles"][found[0]])
        places.harden(store, scene_id(store, title), CENTER_ID, [
            places.way(i, o, s) for i, o in enumerate(places.card(store, scene_id(store, title), CENTER_ID, NOW)["obstacles"])
            for s in o["solutions"] if s["type"] == "secret"], NOW)


# ---- a robbery that nobody could stop

def win(store, thief, now=NOW, found=()):
    claims = ready(store, thief)
    job = ops.current(store, thief, now)
    for index in found:
        place = next(p for p, s in enumerate(job.card["obstacles"][index]["solutions"]) if s["type"] == "secret")
        job.found.append(f"s{index}.{place}")
        claims[index] = f"s{index}.{place}"
    ops._save(store, job)
    return ops.go(store, thief, claims, None, ("a", "b"), 1, now, Dice(5, 5))


def test_a_robbery_ends_the_time_in_office():
    store = city()
    boss, thief = bank_of(store), newcomer(store, 2)
    ops.start(store, thief, scene_id(store), NOW)
    weak = body.weakness(store, boss)
    result = win(store, thief, found=[KEY])
    assert result.ousted["player_id"] == boss and offices.mine(store, boss, NOW) is None
    assert body.weakness(store, boss) != weak
    assert places.card(store, scene_id(store), CENTER_ID, NOW)["who"]["name"] == "آقای وسواسی"


def test_a_weakness_that_was_not_used_stays():
    store = city()
    boss, thief = bank_of(store), newcomer(store, 2)
    ops.start(store, thief, scene_id(store), NOW)
    weak = body.weakness(store, boss)
    assert win(store, thief).ousted and body.weakness(store, boss) == weak


def test_a_lost_robbery_leaves_the_office():
    store = city()
    boss, thief = bank_of(store), newcomer(store, 2)
    ops.start(store, thief, scene_id(store), NOW)
    ops.go(store, thief, {}, None, ("a", "b"), 1, NOW, Dice(0, 1))
    assert offices.mine(store, boss, NOW)


# ---- somebody else's neighborhood

def test_a_new_job_can_move_to_another_neighborhood():
    store = city()
    there = store.neighborhood_for_chat(-1)["id"]
    boss, thief = bank_of(store, 1, there), newcomer(store, 2)
    ops.start(store, thief, scene_id(store), NOW)
    job = ops.relocate(store, thief, there, NOW)
    assert job.hood == there and job.card["who"]["name"] == store.player(boss)["nickname"]
    win(store, thief)
    assert places.card(store, scene_id(store), there, NOW)["wins"] == 1
    assert not places.card(store, scene_id(store), CENTER_ID, NOW).get("wins")
    assert offices.mine(store, boss, NOW) is None


def test_a_job_that_was_worked_on_stays_where_it_is():
    store = city()
    there = store.neighborhood_for_chat(-1)["id"]
    thief = newcomer(store, 2)
    ops.start(store, thief, scene_id(store), NOW)
    ops.scout(store, thief, NOW, Dice(5, 5))
    refused("job_begun", ops.relocate, store, thief, there, NOW)
    refused("unknown_hood", ops.relocate, store, newcomer_with_job(store), 999, NOW)


def newcomer_with_job(store):
    me = newcomer(store, 9)
    ops.start(store, me, scene_id(store), NOW)
    return me


# ---- the alarm, as the players see it

def guarded_town(prepared=5, **options):
    """Player 20 is ready to rob the bank of player 30."""
    town = town_with(**options)
    tap(town, "drop")
    town.dm(BOSS, "/start")
    town.store.run("UPDATE players SET coins=5000")
    town.tap(BOSS, f"office:{scene_id(town.store)}", chat=BOSS)
    tap(town, f"scene:{scene_id(town.store)}")
    equip(town, prepared)
    town.sent.clear()
    town.rolled.clear()
    return town


def raid(town):
    return town.store.one("SELECT * FROM raids")


def boss_taps(town, index):
    return town.tap(BOSS, f"guard:{raid(town)['job_id']}:{index}", chat=BOSS)


def to(town, tg_id):
    return [message for message in town.sent if message.chat_id == tg_id]


def energy(town, tg_id=ME):
    return town.store.energy(town.player(tg_id)["id"], town.now)


def test_the_holder_hears_of_it_and_the_dice_wait():
    town = guarded_town()
    before = energy(town)
    tap(town, "went")
    assert not town.rolled and raid(town) and energy(town) == before - ops.GO_COST
    alarm = to(town, BOSS)[-1]
    assert town.player(ME)["nickname"] not in alarm.text
    assert sum(b.data.startswith("guard:") for row in alarm.buttons for b in row) == 6
    assert "۱۰ دقیقه" in to(town, ME)[-1].text


def test_a_guard_lowers_the_chance():
    town = guarded_town()
    tap(town, "went")
    boss_taps(town, 2)
    assert "۷۲٪" in "\n".join(m.text for m in to(town, ME)) and len(town.rolled) == 2
    assert raid(town) is None


def test_a_fitting_thing_lowers_it_twice():
    town = guarded_town()
    body.give_tool(town.store, town.player(BOSS)["id"], int(ref(town.store, "اسپری رنگ")[1:]))
    tap(town, "went")
    boss_taps(town, 2)
    assert "۵۸٪" in "\n".join(m.text for m in to(town, ME))


def test_nobody_answers_for_ten_minutes():
    town = guarded_town()
    tap(town, "went")
    town.now += 599
    town.tick()
    assert not town.rolled
    town.now += 1
    town.tick()
    assert len(town.rolled) == 2 and raid(town) is None
    assert "۸۳٪" in "\n".join(m.text for m in to(town, ME))
    town.tick()
    assert len(town.rolled) == 2


def test_the_holder_can_let_it_go():
    town = guarded_town()
    tap(town, "went")
    boss_taps(town, -1)
    assert "۸۳٪" in "\n".join(m.text for m in to(town, ME))


def test_two_answers_count_once():
    town = guarded_town()
    tap(town, "went")
    number = raid(town)["job_id"]
    boss_taps(town, 2)
    assert town.tap(BOSS, f"guard:{number}:1", chat=BOSS) == words.REFUSED["guard_late"]
    assert len(town.rolled) == 2


def test_only_the_holder_can_answer():
    town = guarded_town()
    tap(town, "went")
    assert town.tap(44, f"guard:{raid(town)['job_id']}:2", chat=44).startswith(words.REFUSED["guard_late"])
    assert not town.rolled


def test_while_the_holder_thinks_the_job_waits():
    town = guarded_town()
    tap(town, "went")
    before = energy(town)
    for button in ("went", "scout", "drop", "shop", "go"):
        assert tap(town, button) == words.REFUSED["in_raid"]
    assert energy(town) == before and len(town.store.all("SELECT * FROM raids")) == 1


def test_who_stops_a_robbery_is_paid_once_a_day():
    town = guarded_town(prepared=0)
    boss = town.player(BOSS)["id"]
    before = coins(town.store, boss)
    for _ in range(2):
        tap(town, "went")
        town.app.rng.numbers = [0, 1]
        boss_taps(town, 2)
        town.store.run("UPDATE players SET jail_until=0, energy=10 WHERE id=?", town.player(ME)["id"])
    assert coins(town.store, boss) == before + offices.STOPPED
    assert offices.mine(town.store, boss, town.now)


def test_who_let_it_go_is_not_paid():
    town = guarded_town(prepared=0)
    boss = town.player(BOSS)["id"]
    before = coins(town.store, boss)
    tap(town, "went")
    town.app.rng.numbers = [0, 1]
    boss_taps(town, -1)
    assert coins(town.store, boss) == before


def test_the_holder_is_told_that_the_office_is_gone():
    town = guarded_town()
    tap(town, "went")
    town.app.rng.numbers = [5, 5]
    boss_taps(town, 2)
    assert "رئیس بانک" in to(town, BOSS)[-1].text and offices.mine(town.store, town.player(BOSS)["id"], town.now) is None


@pytest.mark.parametrize("change", ["dm=0", "jail_until=1e12", "hospital_until=1e12"])
def test_a_holder_who_cannot_answer_is_not_waited_for(change):
    town = guarded_town()
    town.store.run(f"UPDATE players SET {change} WHERE tg_id=?", BOSS)
    tap(town, "went")
    assert len(town.rolled) == 2 and raid(town) is None


def test_an_alarm_that_does_not_arrive_is_not_waited_for():
    town = guarded_town()
    deliver = town.app.out

    async def out(message):
        return None if message.chat_id == BOSS else await deliver(message)

    town.app.out = out
    tap(town, "went")
    assert len(town.rolled) == 2 and raid(town) is None


def test_a_written_plan_waits_too_and_keeps_its_story():
    town = guarded_town()
    spray = ref(town.store, "اسپری رنگ")
    town.referee.answers = [{"allowed": True, "uses": [{"obstacle": 3, "with": spray, "words": "دوربین رو رنگ می‌کنم"}],
                             "ideas": [], "open": "شب بود.",
                             "lines": [{"obstacle": 3, "win": "رنگ پاشید", "lose": "رنگ تموم شد"}],
                             "end": "رفت.", "noisy": "صدا داد."}]
    tap(town, "go")
    town.dm(ME, "دوربین رو رنگ می‌کنم")
    assert raid(town) and not town.rolled
    boss_taps(town, 0)
    assert "شب بود" in "\n".join(m.text for m in to(town, ME)) and len(town.rolled) == 2


def test_a_restart_in_the_middle_keeps_the_raid():
    town = guarded_town()
    tap(town, "went")
    town.store.run("UPDATE raids SET state='rolling'")  # the bot stopped while the dice fell
    again = Town(store=town.store, start=town.now)
    again.run(again.app.recover())
    again.tick()
    assert len(again.rolled) == 2 and raid(town) is None


def test_a_robber_who_went_to_jail_gets_the_energy_back():
    town = guarded_town()
    before = energy(town)
    tap(town, "went")
    town.store.run("UPDATE players SET jail_until=? WHERE tg_id=?", town.now + 1800, ME)
    boss_taps(town, 2)
    assert not town.rolled and raid(town) is None and energy(town) == before
    assert ops.current(town.store, town.player(ME)["id"], town.now).state == "open"


def test_a_busy_robber_is_tried_again():
    town = guarded_town()
    tap(town, "went")
    robber = town.player(ME)["id"]
    town.store.busy.add(robber)
    boss_taps(town, 2)
    assert not town.rolled and raid(town)
    town.store.busy.discard(robber)
    town.tick()
    assert len(town.rolled) == 2 and raid(town) is None


def test_an_error_does_not_lock_the_job(monkeypatch):
    town = guarded_town()
    before = energy(town)
    tap(town, "went")

    def broken(*args, **kwargs):
        raise RuntimeError("bug")

    monkeypatch.setattr(ops, "go", broken)
    boss_taps(town, 2)
    assert raid(town) is None and energy(town) == before


# ---- the screens

def test_the_offices_are_on_the_status_screen():
    town = town_with()
    town.dm(ME, "/me")
    shown = town.sent[-1]
    assert body.weakness(town.store, town.player(ME)["id"]) in shown.text
    assert "offices" in [b.data for row in shown.buttons for b in row]
    tap(town, "offices")
    assert "رئیس بانک" in town.sent[-1].text + str(town.sent[-1].buttons)


def test_a_group_hears_who_took_an_office():
    town = Town()
    town.group(ME, "/start")
    town.dm(ME, "/start")
    town.store.run("UPDATE players SET coins=5000, neighborhood_id=(SELECT id FROM neighborhoods WHERE chat_id=?)", GROUP)
    town.sent.clear()
    town.tap(ME, f"office:{scene_id(town.store)}", chat=ME)
    assert any(m.chat_id == GROUP and "رئیس بانک" in m.text for m in town.sent)


def test_a_job_can_go_to_another_neighborhood_by_button():
    town = town_with()
    there = town.store.neighborhood_for_chat(-77)
    tap(town, "places")
    assert f"place:{there['id']}" in [b.data for row in town.sent[-1].buttons for b in row]
    tap(town, f"place:{there['id']}")
    assert there["name"] in town.sent[-1].text


def test_the_page_knows_the_offices_and_the_alarm():
    town = guarded_town()
    tap(town, "went")
    boss, thief = (picture(town.app, town.player(tg_id)) for tg_id in (BOSS, ME))
    assert boss["alarm"]["title"] == BANK and len(boss["alarm"]["obstacles"]) == 5
    assert boss["me"]["weakness"] and [o for o in boss["offices"] if o["mine"]]
    assert thief["job"]["raid"]["left"] == offices.GUARD_SECONDS and thief["alarm"] is None
    assert "was" not in thief["job"]["who"] and boss["me"]["weakness"] not in json.dumps(thief, ensure_ascii=False)
