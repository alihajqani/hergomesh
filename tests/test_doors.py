"""A lost job, a cell and a missing coin open a door instead of closing one."""

import asyncio

import pytest

from fakes import Dice
from hergomesh import stats
from hergomesh.bot import texts as words
from hergomesh.game import freetext, jail, operations as ops, plans, world
from hergomesh.game.rules import CITY_PAY, ODDS, fa, needed
from test_freetext import ENDS, idle, play, refused as text_refused
from test_operations import BANK, NOW, go, job, ready, ref, refused, scene_id, world_with_job
from test_screens import ME, answer, last_buttons, me as player, tap, town_with

LOCKSMITH = {"type": "helper", "name": "پیرمرد قفل‌ساز", "cost": 3}
BREAKOUT = "فراری دادن عموکریم از بازداشتگاه"


def lose(store, me, claims, idea=None):
    return go(store, me, claims, idea, Dice(0, 1, 99))  # shows 3, no jail


# ---- a lost job tells something

def test_a_lost_job_gives_away_a_secret_of_the_obstacle_that_broke_it():
    store, me = world_with_job()
    result = lose(store, me, {})
    assert (result.door.what, result.door.obstacle) == ("secret", "نگهبان دم در")
    assert "ساعت دو" in result.door.text
    assert job(store, me).found == ["s0.0"] and "s0.0" in ops.have(store, job(store, me))


def test_the_next_loss_tells_the_next_thing():
    store, me = world_with_job()
    store.run("UPDATE players SET energy=10 WHERE id=?", me)
    told = [lose(store, me, {}).door for _ in range(4)]
    assert [door.what for door in told] == ["secret", "hint", "hint", "secret"]
    assert "سوسک" in told[3].text


def test_a_solved_obstacle_is_not_the_one_that_broke_the_plan():
    store, me = world_with_job()
    door = lose(store, me, ready(store, me, 1)).door
    assert door.obstacle != "نگهبان دم در" and "سوسک" in door.text


def test_a_full_plan_that_loses_still_learns_a_secret_for_the_next_try():
    store, me = world_with_job()
    door = lose(store, me, ready(store, me)).door  # the tools are gone, a secret is not
    assert door.what == "secret"


def test_what_the_gym_must_solve_is_no_news():
    store, me = world_with_job()
    store.run("UPDATE players SET energy=1000 WHERE id=?", me)
    doors = []
    while (door := lose(store, me, {}).door) is not None:
        doors.append(door.obstacle)
        store.run("UPDATE players SET energy=1000 WHERE id=?", me)
    assert doors and not any("کیسه" in name for name in doors)


def test_a_win_or_a_chase_tells_nothing():
    store, me = world_with_job()
    assert go(store, me, ready(store, me, 3)).door is None


def test_the_player_reads_what_the_loss_gave_away():
    town = town_with()
    town.app.rng = Dice(0, 1, 99)
    tap(town, "went")
    assert "🚪" in town.sent[-1].text and "ساعت دو" in town.sent[-1].text
    tap(town, "card")
    assert "✅ نگهبان دم در" in town.sent[-1].text


# ---- looking costs nothing

def test_opening_a_job_is_free_even_without_energy():
    store, me = idle()
    store.run("UPDATE players SET energy=0 WHERE id=?", me)
    ops.start(store, me, scene_id(store), NOW)
    assert store.player(me)["energy"] == 0 and job(store, me)


def test_the_first_five_goals_of_a_day_are_free_and_share_the_count_with_small_talk():
    store, me = idle()
    goal = {"goal": True, "scene": scene_id(store)}
    for _ in range(4):
        play(freetext.goal, store, me, "بانک", goal)
        ops.drop(store, me, NOW)
    play(freetext.goal, store, me, "سلام", {"goal": False, "reply": "سلام!"})
    assert store.player(me)["energy"] == 10
    play(freetext.goal, store, me, "بانک", goal)
    assert store.player(me)["energy"] == 9


def test_a_goal_needs_energy_only_when_the_free_ones_are_used():
    store, me = idle()
    store.run("UPDATE players SET energy=0 WHERE id=?", me)
    assert play(freetext.goal, store, me, "بانک", {"goal": True, "scene": scene_id(store)}).status == "started"
    ops.drop(store, me, NOW)
    store.run("UPDATE chats SET count=5")
    text_refused("no_energy", freetext.goal, store, me, "بانک")


# ---- the pay

def test_a_prepared_job_pays_more_for_its_energy_than_a_quick_one():
    quick = max(ODDS_CHANCE[level] * CITY_PAY[level] / plans.PLAN_COST for level in words.JOBS)
    assert quick < 32
    assert [world.TIERS[tier][2] for tier in range(1, 6)] == [180, 320, 600, 1000, 2400]


ODDS_CHANCE = {level: {5: 30, 7: 21, 8: 15, 9: 10, 11: 3}[needed(chance)] / 36 for level, (chance, _) in ODDS.items()}


def test_robbing_a_player_still_takes_up_to_250():
    assert ODDS[3][1] == 250 and CITY_PAY[3] == 150


# ---- the player's own names

def offered(store, me, text, **more):
    return play(freetext.step, store, me, text, {"move": "buy", "thing": LOCKSMITH, **ENDS, **more})


def test_a_helper_keeps_the_name_that_the_player_gave():
    store, me = world_with_job(BREAKOUT)
    reply = offered(store, me, "ممد تیزدست رو با خودم می‌برم", alias="ممد تیزدست",
                    success_text="رفت سراغ پیرمرد قفل‌ساز.")
    assert reply.thing["name"] == "ممد تیزدست"
    ops.buy(store, me, reply.thing["id"], NOW)
    mine = ops.have(store, job(store, me))[f"t{reply.thing['id']}"]
    assert (mine["name"], mine["alias"]) == ("پیرمرد قفل‌ساز", "ممد تیزدست")
    marks = go(store, me, {1: f"t{reply.thing['id']}"}).marks  # the lock of the cells
    assert "ممد تیزدست" in [mark.how for mark in marks]


@pytest.mark.parametrize("alias", ["رستم دستان", "", "پیرمرد قفل‌ساز", None, 5, "اسلحه‌چی", "م"])
def test_a_name_that_the_player_did_not_write_is_not_used(alias):
    store, me = world_with_job(BREAKOUT)
    reply = offered(store, me, "پیرمرد قفل‌ساز و اسلحه‌چی و م رو می‌برم", alias=alias)
    assert reply.thing["name"] == "پیرمرد قفل‌ساز"


@pytest.mark.parametrize("story, told", [
    ("کلید وانت پسرخاله‌م رو گرفت.", "کلید وانت پسرخاله‌م رو گرفت."),  # said already, not twice
    ("وانت راه افتاد؛ وانت پسرخاله‌م!", "وانت پسرخاله‌م راه افتاد؛ وانت پسرخاله‌م!"),
    ("وانتی رد شد.", "وانتی رد شد."),  # another word
])
def test_a_name_that_holds_the_name_of_the_thing_is_not_doubled(story, told):
    store, me = world_with_job(BREAKOUT)
    reply = play(freetext.step, store, me, "وانت پسرخاله‌م رو قرض می‌گیرم", {
        "move": "get", "thing": {"type": "tool", "name": "وانت"}, "alias": "وانت پسرخاله‌م",
        "success_text": story, "fail_text": "نشد!"})
    assert reply.step.ok and reply.text == told and reply.thing["name"] == "وانت پسرخاله‌م"


def test_a_line_that_makes_two_people_of_one_is_not_told():
    store, me = world_with_job(BREAKOUT)
    reply = offered(store, me, "ممد تیزدست رو می‌برم", alias="ممد تیزدست", reply="ممد تیزدست دستش گرمه.",
                    success_text="ممد تیزدست نشست کنار پیرمرد قفل‌ساز.")
    assert reply.text == "ممد تیزدست دستش گرمه."
    assert ops.buy(store, me, reply.thing["id"], NOW)["line"] == ""


def test_the_name_belongs_to_this_job_only():
    store, me = world_with_job(BREAKOUT)
    offered(store, me, "ممد تیزدست رو می‌برم", alias="ممد تیزدست")
    ops.drop(store, me, NOW)
    ops.start(store, me, scene_id(store, BREAKOUT), NOW)
    assert offered(store, me, "قفل‌ساز می‌برم").thing["name"] == "پیرمرد قفل‌ساز"


def test_the_referee_hears_the_players_name_in_the_final_plan():
    store, me = world_with_job(BREAKOUT)
    thing = offered(store, me, "ممد تیزدست رو می‌برم", alias="ممد تیزدست").thing
    ops.buy(store, me, thing["id"], NOW)
    facts = play(freetext.final, store, me, "ممد قفل رو باز می‌کنه", {"uses": [], "ideas": [], **ENDS}).referee.asked[0][1]
    assert {"ref": f"t{thing['id']}", "type": "helper", "name": "پیرمرد قفل‌ساز", "alias": "ممد تیزدست"} in facts["have"]


def test_the_whole_way_with_a_name_on_the_screen():
    town = town_with(BREAKOUT)
    answer(town, {"move": "buy", "thing": LOCKSMITH, "alias": "ممد تیزدست",
                  "reply": "ممد دستش تو قفل گرمه.", "success_text": "با یه چایی پیرمرد قفل‌ساز رو راضی کرد.",
                  "fail_text": "نیومد."})
    town.dm(ME, "ممد تیزدست رو با خودم می‌برم")
    offer = town.sent[-1].text
    assert "ممد دستش تو قفل گرمه." in offer and "🤝 ممد تیزدست" in offer
    buy = next(d for d in last_buttons(town) if d.startswith("buy:"))
    tap(town, buy)
    card = town.sent[-1].text
    assert "با یه چایی ممد تیزدست رو راضی کرد." in card and "🎒 همراهته: ممد تیزدست" in card
    assert "پیرمرد قفل‌ساز" not in card


# ---- the lost lines

def test_an_offer_does_not_repeat_a_price_that_the_model_made_up():
    store, me = world_with_job(BREAKOUT)
    assert offered(store, me, "قفل‌ساز", reply="ده سکه می‌گیره، ارزون‌تره.").text == ""
    assert offered(store, me, "قفل‌ساز", reply="دستش گرمه.").text == "دستش گرمه."


def test_the_line_of_a_purchase_is_told_once():
    town = town_with(BREAKOUT)
    answer(town, {"move": "buy", "thing": LOCKSMITH, **ENDS})
    town.dm(ME, "قفل‌ساز می‌برم")
    tap(town, next(d for d in last_buttons(town) if d.startswith("buy:")))
    assert town.sent[-1].text.startswith("شد!")
    tap(town, "card")
    assert "شد!" not in town.sent[-1].text


def test_too_few_coins_still_show_the_offer_and_what_is_missing():
    town = town_with(BREAKOUT, coins=150)
    answer(town, {"move": "buy", "thing": LOCKSMITH, "reply": "دستش گرمه.", **ENDS})
    town.dm(ME, "قفل‌ساز می‌برم")
    text = town.sent[-1].text
    assert "دستش گرمه." in text and f"{fa(50)} سکه کم داری" in text
    assert "card" in last_buttons(town) and not any(d.startswith("buy:") for d in last_buttons(town))


# ---- jail is a place

def jailed(title=BANK):
    store, me = world_with_job(title)
    store.run("UPDATE players SET jail_until=? WHERE id=?", NOW + 1800, me)
    return store, me


def test_a_cellmate_tells_one_thing_about_the_open_job_for_free():
    store, me = jailed()
    energy = store.player(me)["energy"]
    lead = jail.talk(store, me, NOW)
    assert (lead.what, lead.text) == ("obstacle", "دوربین راهرو") and 2 in job(store, me).seen
    assert store.player(me)["energy"] == energy
    refused("cell_used", jail.talk, store, me, NOW + 1)


def test_training_in_the_cell_is_free_and_uses_the_same_chance():
    store, me = jailed()
    store.run("UPDATE players SET energy=0, energy_at=? WHERE id=?", NOW, me)
    assert jail.train(store, me, NOW).progress == 1
    refused("cell_used", jail.talk, store, me, NOW + 1)
    assert not jail.may(store, me, NOW + 1)


def test_the_cell_is_only_for_prisoners():
    store, me = world_with_job()
    refused("free", jail.talk, store, me, NOW)
    refused("free", jail.train, store, me, NOW)
    store, me = jailed()
    store.run("UPDATE players SET banned=1 WHERE id=?", me)
    refused("banned", jail.talk, store, me, NOW)


def test_a_failed_escape_is_the_same_stay_and_a_new_sentence_is_another():
    store, me = jailed()
    jail.talk(store, me, NOW)
    plans.escape(store, me, NOW, Dice(0, 1))
    assert not jail.may(store, me, NOW)
    store.run("UPDATE players SET jail_until=? WHERE id=?", NOW + 9999, me)
    assert jail.may(store, me, NOW)


def test_a_chance_that_brings_nothing_is_not_used():
    store, me = jailed()
    strength = int(ref(store, "زور")[1:])
    store.run("UPDATE skills SET trained_at=? WHERE player_id=? AND thing_id=?", NOW, me, strength)
    refused("trained", jail.train, store, me, NOW)
    ops_job = job(store, me)
    ops.drop(store, me, NOW)
    refused("no_job", jail.talk, store, me, NOW)
    assert ops_job and jail.may(store, me, NOW)


def test_the_cell_has_buttons_and_answers():
    town = town_with()
    town.store.run("UPDATE players SET jail_until=?", town.now + 1800)
    town.dm(ME, "حالا چی‌کار می‌تونم بکنم")
    assert town.sent[-1].text == words.REFUSED["jail"]
    assert {"escape", "cell:talk", "cell:train"} <= set(last_buttons(town))
    tap(town, "cell:talk")
    assert "دوربین راهرو" in town.sent[-1].text and "escape" in last_buttons(town)
    assert "cell:train" not in last_buttons(town)
    assert tap(town, "cell:talk") == words.REFUSED["cell_used"]
    assert tap(town, "cell:x") == words.BAD_BUTTON
    assert words.BAD_BUTTON in town.tap(ME, "cell:talk")  # not in a group


def test_two_taps_at_once_tell_one_thing():
    town = town_with()
    town.store.run("UPDATE players SET jail_until=?", town.now + 1800)

    async def twice():
        popups = await asyncio.gather(*(town.app.callback(ME, ME, "cell:talk") for _ in range(2)))
        for popup in popups:
            if popup.after:
                await popup.after
        return [popup.text for popup in popups]
    assert asyncio.run(twice()).count(words.REFUSED["cell_used"]) == 1
    assert len(job(town.store, player(town)["id"], town.now).seen) == 5


def test_a_prisoner_without_a_job_is_offered_only_the_training():
    town = town_with()
    tap(town, "drop")
    town.store.run("UPDATE players SET jail_until=?", town.now + 1800)
    town.dm(ME, words.KEY_ME)
    assert "cell:train" in last_buttons(town) and "cell:talk" not in last_buttons(town)


# ---- a look is not an operation

def test_statistics_count_operations_and_not_looks():
    store, me = world_with_job()
    ops.drop(store, me, NOW)  # only looked
    assert stats.report(store, NOW)["jobs"] == (0, 0)
    ops.start(store, me, scene_id(store), NOW)
    ops.scout(store, me, NOW, Dice())
    assert stats.report(store, NOW)["jobs"] == (1, 0)
    ops.drop(store, me, NOW)
    ops.start(store, me, scene_id(store), NOW)
    lose(store, me, {})  # carried out without a single step
    assert stats.report(store, NOW)["jobs"] == (2, 0)


def test_a_second_look_is_not_a_second_operation():
    store, me = world_with_job()
    ops.scout(store, me, NOW, Dice())
    ops.drop(store, me, NOW)
    ops.start(store, me, scene_id(store), NOW + 1)
    assert stats.report(store, NOW + 8 * 86400)["again"] == (0, 1)


# ---- what being free must not give away (from the code review of 2026-12-23)

def spent(store, me):
    return store.one("SELECT count FROM chats WHERE player_id=?", me)["count"]


def test_goals_that_the_model_refuses_use_up_the_free_texts():
    store, me = idle()
    store.run("UPDATE players SET energy=0 WHERE id=?", me)
    for _ in range(freetext.FREE_TEXTS):
        assert play(freetext.goal, store, me, "بد", {"allowed": False}).status == "rejected"
    text_refused("no_energy", freetext.goal, store, me, "بد", {"allowed": False})


def test_a_goal_that_the_game_refuses_counts_too():
    store, me = world_with_job()
    go(store, me, ready(store, me))  # won, so this scene rests for a week
    text_refused("won_recently", freetext.goal, store, me, "بانک", {"goal": True, "scene": scene_id(store)})
    assert spent(store, me) == 1


def test_a_text_is_counted_once_and_never_charged_twice():
    store, me = idle()
    play(freetext.goal, store, me, "سلام", {"goal": False, "reply": "سلام!"})
    assert spent(store, me) == 1
    store.run("UPDATE chats SET count=?", freetext.FREE_TEXTS)
    play(freetext.goal, store, me, "بد", {"allowed": False})
    assert store.player(me)["energy"] == 9


def test_no_answer_uses_no_free_text():
    store, me = idle()
    assert play(freetext.goal, store, me, "بانک").status == "no_model"
    assert not store.one("SELECT 1 FROM chats")


def test_a_purchase_does_not_tell_a_price_that_the_model_made_up():
    store, me = world_with_job(BREAKOUT)
    thing = offered(store, me, "قفل‌ساز می‌برم", success_text="با ۱۰ سکه راضی شد.").thing
    assert ops.buy(store, me, thing["id"], NOW)["line"] == ""


def test_a_name_stays_when_the_player_leaves_it_out():
    store, me = world_with_job(BREAKOUT)
    offered(store, me, "ممد تیزدست رو می‌برم", alias="ممد تیزدست")
    reply = offered(store, me, "همون قفل‌ساز رو می‌خرم")
    assert reply.thing["name"] == "ممد تیزدست"
    assert offered(store, me, "نه، اکبر آچار رو می‌برم", alias="اکبر آچار").thing["name"] == "اکبر آچار"


def test_a_name_goes_with_the_helper_who_was_lost():
    store, me = world_with_job(BREAKOUT)
    thing = offered(store, me, "ممد تیزدست رو می‌برم", alias="ممد تیزدست").thing
    ops.buy(store, me, thing["id"], NOW)
    lose(store, me, {1: f"t{thing['id']}"})
    assert offered(store, me, "یه قفل‌ساز حرفه‌ای‌تر می‌برم").thing["name"] == "پیرمرد قفل‌ساز"


def test_a_helper_who_was_not_used_keeps_the_name_after_a_loss():
    store, me = world_with_job(BREAKOUT)
    thing = offered(store, me, "ممد تیزدست رو می‌برم", alias="ممد تیزدست").thing
    ops.buy(store, me, thing["id"], NOW)
    lose(store, me, {})
    assert ops.have(store, job(store, me))[f"t{thing['id']}"]["alias"] == "ممد تیزدست"


def test_opening_a_scene_again_shows_the_same_shop():
    store, me = world_with_job()
    first = [row["id"] for row in ops.shelf(store, job(store, me))]
    for _ in range(3):
        ops.drop(store, me, NOW)
        ops.start(store, me, scene_id(store), NOW)
        assert [row["id"] for row in ops.shelf(store, job(store, me))] == first


def test_a_new_thing_in_the_city_does_not_shuffle_the_shop():
    store, me = world_with_job()
    first = {row["id"] for row in ops.shelf(store, job(store, me))}
    for number in "ابپت":
        world.add_thing(store, "tool", f"چیز {number}")
        now = {row["id"] for row in ops.shelf(store, job(store, me))}
        assert len(first - now) <= 1  # at most the new thing takes one place
        first = now


def test_two_scenes_have_different_decoys():
    store, me = world_with_job()
    bank = {row["id"] for row in ops.shelf(store, job(store, me))}
    ops.drop(store, me, NOW)
    ops.start(store, me, scene_id(store, BREAKOUT), NOW)
    assert {row["id"] for row in ops.shelf(store, job(store, me))} != bank


# ---- being understood (from the owner's game of 2026-12-23)

LOCK_TOOL = {"type": "tool", "name": "قفل‌بازکنی", "cost": 2}  # the name of a skill
KITE = {"type": "tool", "name": "بادبادک غول‌پیکر", "cost": 2}


def test_a_skill_is_not_a_tool_and_a_misread_text_is_free():
    store, me = world_with_job(BREAKOUT)
    before = store.player(me)["energy"]
    for move in ("get", "buy"):
        reply = play(freetext.step, store, me, "ممد سگ دست رو می‌برم", {"move": move, "thing": LOCK_TOOL, **ENDS})
        assert reply.status == "unclear"
    assert store.player(me)["energy"] == before
    assert world.find_thing(store, "tool", "قفل‌بازکنی") is None
    with pytest.raises(ValueError):
        world.add_thing(store, "tool", "قفل بازکنی")


def test_the_player_is_told_that_the_text_was_not_understood():
    town = town_with(BREAKOUT)
    answer(town, {"move": "get", "thing": LOCK_TOOL, **ENDS})
    town.dm(ME, "ممد سگ دست رو می‌برم")
    assert town.sent[-1].text.startswith(words.UNCLEAR) and "scout" in last_buttons(town) and not town.rolled


@pytest.mark.parametrize("step, told", [
    ({"move": "get", "thing": {"type": "tool", "name": "موتور"}}, "موتور"),
    ({"move": "get", "thing": {"type": "tool", "name": "موتور"}, "alias": "رخش"}, "رخش"),
    ({"move": "scout", "obstacle": 2}, "قفل بازداشتگاه"),
    ({"move": "scout"}, "شناسایی")])
def test_the_odds_say_what_the_game_understood(step, told):
    town = town_with(BREAKOUT)
    answer(town, {**step, **ENDS})
    town.dm(ME, "رخش رو جور می‌کنم")
    odds = next(m.text for m in town.sent if "🎲 جمع دو تاس" in m.text)
    assert told in odds.split("🎲")[0]


def test_the_buttons_say_it_too():
    town = town_with(BREAKOUT)
    tap(town, f"grab:{ref(town.store, 'موتور')[1:]}")
    assert "موتور" in next(m.text for m in town.sent if "🎲 جمع دو تاس" in m.text)


def test_no_word_about_waiting_after_the_dice_are_thrown():
    town = town_with(BREAKOUT)
    answer(town, {"move": "scout", **ENDS})
    works = town.app._wait_with_progress

    async def fast(chat_id, message_id, work, **options):
        return await works(chat_id, message_id, work, **options | {"intervals": (0.02, 0.03)})

    async def long_dice(seconds):
        await asyncio.sleep(0.1)
    town.app._wait_with_progress, town.app.pause = fast, long_dice
    town.dm(ME, "می‌پام")
    assert not any("ثانیه گذشته" in m.text for m in town.sent)


def test_a_new_tool_that_was_not_got_stays_out_of_the_city():
    store, me = world_with_job()
    reply = play(freetext.step, store, me, "بادبادک کاوه رو می‌گیرم",
                 {"move": "get", "thing": KITE, "alias": "بادبادک کاوه", **ENDS}, dice=Dice(0, 1))
    assert not reply.step.ok and reply.thing["name"] == "بادبادک کاوه"
    assert world.find_thing(store, "tool", KITE["name"]) is None and job(store, me).offers == {}
    assert play(freetext.step, store, me, "بادبادک", {"move": "get", "thing": KITE, **ENDS}).step.ok
    assert world.find_thing(store, "tool", KITE["name"])


def test_a_known_tool_that_was_not_got_stays_in_the_city():
    store, me = world_with_job()
    play(freetext.step, store, me, "موتور", {"move": "get", "thing": {"type": "tool", "name": "موتور"}, **ENDS},
         dice=Dice(0, 1))
    assert world.find_thing(store, "tool", "موتور")


# ---- the buttons under one's own story

def test_a_story_can_be_shared_only_from_a_neighborhood_and_nobody_reports_their_own():
    town = town_with()
    town.store.run("UPDATE players SET energy=10")
    town.app.rng = Dice(0, 1, 99)
    tap(town, "went")
    assert not any(d.startswith(("share:", "report:")) for d in last_buttons(town))
    town.group(ME, "/here")
    town.app.rng = Dice(0, 1, 99)
    tap(town, "went")
    assert any(d.startswith("share:") for d in last_buttons(town))
    assert not any(d.startswith("report:") for d in last_buttons(town))
