"""Operations as the player sees them."""

import asyncio

import pytest

from fakes import Dice
from hergomesh.bot import texts as words
from hergomesh.bot.controller import Edit, Send
from hergomesh.game import operations as ops, world
from hergomesh.game.rules import fa
from test_controller import GROUP, Town, texts
from test_freetext import draft
from test_operations import BANK, DAY, TOOLS, give, ready, ref, scene_id

ENDS = {"success_text": "شد!", "fail_text": "نشد!"}
ME = 20


def town_with(title=BANK, coins=5000, **options):
    """A town where player 20 has just taken a job."""
    town = Town(**options)
    town.dm(ME, "/start")
    town.store.run("UPDATE players SET coins=?", coins)
    town.store.run("UPDATE skills SET level=1")
    tap(town, f"scene:{scene_id(town.store, title)}")
    return town


def tap(town, data, message_id=None):
    return town.tap(ME, data, chat=ME, message_id=message_id)


def me(town):
    return town.player(ME)


def job(town):
    return ops.current(town.store, me(town)["id"], town.now)


def answer(town, *answers):
    town.referee.answers = [{"allowed": True} | a for a in answers]


def equip(town, count=5):
    ready(town.store, me(town)["id"], count)


def last_buttons(town):
    return town.buttons(town.sent[-1])


# ---- by buttons

def test_failed_final_judging_keeps_the_job_open_and_explains_the_free_retry():
    town = town_with()
    player_id = me(town)["id"]
    energy = town.store.player(player_id)["energy"]
    tap(town, "go")

    town.dm(ME, "my detailed plan")

    result = town.sent[-1]
    assert words.NO_MODEL_FINAL in result.text
    assert "دوباره بفرست" in result.text and "تاسی هم نریختیم" in result.text
    assert "go" in town.buttons(result)
    assert town.store.player(player_id)["energy"] == energy
    assert job(town).state == "open"
    assert town.rolled == []


def test_slow_work_edits_the_same_waiting_message_with_elapsed_time():
    town = Town()

    async def exercise():
        message_id = await town.app._send(ME, words.WAITING)

        async def slow_work():
            await asyncio.sleep(0.03)
            return "done"

        return await town.app._wait_with_progress(ME, message_id, slow_work(), intervals=(0.001,))

    assert town.run(exercise()) == "done"
    edits = [message for message in town.sent if isinstance(message, Edit)]
    assert edits and all(message.message_id == 1 for message in edits)
    assert all("ثانیه گذشته" in message.text for message in edits)
    assert all("٪" not in message.text and "%" not in message.text for message in edits)
    assert len([message for message in town.sent if isinstance(message, Send)]) == 1


def test_the_jobs_key_offers_scenes_of_the_city():
    town = Town()
    town.dm(ME, words.KEY_JOBS)
    scenes = [d for d in last_buttons(town) if d.startswith("scene:")]
    assert len(scenes) == 3
    tiers = [town.store.one("SELECT tier FROM scenes WHERE id=?", int(d.split(":")[1]))[0] for d in scenes]
    assert tiers[0] <= 2 and tiers[1] == 3 and tiers[2] >= 4


def test_a_whole_operation_by_buttons():
    town = town_with()
    card = town.sent[-1]
    assert BANK in card.text and "نگهبان دم در" in card.text and fa(1000) in card.text
    assert {"scout", "gym", "shop", "go", "drop"} <= set(town.buttons(card))
    tap(town, "scout")
    assert "دوربین راهرو" in town.sent[-1].text
    tap(town, "shop")
    for name in TOOLS:
        thing = ref(town.store, name)[1:]
        assert f"item:{thing}" in last_buttons(town)
        tap(town, f"item:{thing}")
        assert f"buy:{thing}" in last_buttons(town)
        tap(town, f"buy:{thing}")
        assert name in town.sent[-1].text
        tap(town, "shop")
    town.store.run("UPDATE skills SET level=3 WHERE thing_id=?", int(ref(town.store, "زور")[1:]))
    tap(town, "go")
    assert "went" in last_buttons(town)
    tap(town, "went")
    rolling, final = town.sent[-2:]
    assert fa(83) in rolling.text and "✅ نگهبان دم در" in rolling.text
    assert isinstance(final, Send) and fa(1000) in final.text
    assert me(town)["coins"] == 5000 - 100 - 50 - 50 - 200 + 1000
    assert town.buttons(final) == ["jobs"]  # no group to share in


def test_the_result_under_the_dice_does_not_repeat_the_obstacles():
    town = town_with()
    give(town.store, me(town)["id"], *TOOLS)
    tap(town, "went")
    rolling, final = town.sent[-2:]
    assert "نگهبان دم در" in rolling.text and "نگهبان دم در" not in final.text


def test_the_jobs_key_brings_back_the_open_job():
    town = town_with()
    town.dm(ME, words.KEY_JOBS)
    assert BANK in town.sent[-1].text and "scout" in last_buttons(town)


def test_the_card_says_that_something_is_hidden_but_not_how_much():
    vault = town_with("خالی کردن خزانه‌ی شهر").sent[-1].text
    bank = town_with()
    assert words.HIDDEN_LEFT in vault and words.HIDDEN_LEFT in bank.sent[-1].text
    assert "تونل خروجی" not in vault
    tap(bank, "scout")
    assert words.HIDDEN_LEFT not in bank.sent[-1].text


def test_a_tap_changes_its_own_message():
    town = town_with()
    tap(town, "shop", message_id=77)
    assert isinstance(town.sent[-1], Edit) and town.sent[-1].message_id == 77


def test_a_lucky_step_turns_its_card_into_the_odds_and_brings_the_card_under_the_dice():
    town = town_with()
    before = len(town.sent)
    tap(town, "scout", message_id=77)
    odds, card = town.sent[before:]
    assert isinstance(odds, Edit) and odds.message_id == 77 and fa(6) in odds.text  # 70%: six or more
    assert town.rolled[-2:] == [(ME, before + 1)] * 2
    assert isinstance(card, Send) and "scout" in town.buttons(card) and "دوربین راهرو" in card.text


def test_a_second_tap_is_refused_while_the_dice_roll():
    town = town_with()
    energy = me(town)["energy"]
    rolled = asyncio.Event()

    async def dice_still_rolling(seconds):
        await rolled.wait()
    town.app.pause = dice_still_rolling

    async def both():
        first = await town.app.callback(ME, ME, "scout", 77)
        rolling = asyncio.create_task(first.after)
        await asyncio.sleep(0.01)
        second = await town.app.callback(ME, ME, "scout", 77)
        rolled.set()
        await rolling
        return second.text

    assert asyncio.run(both()) == words.REFUSED["busy"]
    assert me(town)["energy"] == energy - 1 and town.store.busy == set()


def test_training_in_the_gym_with_and_without_a_job():
    town = Town()
    town.dm(ME, words.KEY_ME)
    assert "gym" in last_buttons(town)
    tap(town, "gym")
    strength = ref(town.store, "زور")[1:]
    assert {f"train:{strength}", f"coach:{strength}"} <= set(last_buttons(town))
    tap(town, f"train:{strength}")
    assert me(town)["energy"] == 9 and "زور" in town.sent[-1].text
    assert tap(town, f"train:{strength}") == words.REFUSED["trained"]


def test_the_profile_shows_skills_and_tools():
    town = town_with()
    equip(town, 1)
    town.dm(ME, words.KEY_ME)
    assert "زور" in town.sent[-1].text and "لباس نگهبان" in town.sent[-1].text


def test_going_twice_at_once_rolls_once():
    town = town_with()

    async def slow(seconds):
        await asyncio.sleep(0.01)
    town.app.pause = slow

    async def twice():
        async def one():
            popup = await town.app.callback(ME, ME, "went")
            if popup.after:
                await popup.after
            return popup.text
        return await asyncio.gather(one(), one())
    answers = asyncio.run(twice())
    assert answers.count(words.REFUSED["busy"]) == 1
    assert me(town)["energy"] == 8 and town.store.busy == set()


def test_a_lost_operation_leads_back_to_the_card():
    town = town_with()
    town.app.rng = Dice(0, 1, 99)
    tap(town, "went")
    assert "card" in last_buttons(town) and job(town).state == "open"
    tap(town, "card")
    assert "دوربین راهرو" in town.sent[-1].text


def test_dropping_a_job():
    town = town_with()
    tap(town, "drop")
    assert job(town) is None
    assert tap(town, "drop") == words.REFUSED["no_job"]


def test_operation_buttons_do_nothing_in_a_group():
    town = town_with()
    before = len(town.sent)
    for data in ("scene:1", "card", "scout", "gym", "train:1", "coach:1", "shop", "item:1", "buy:1", "grab:1",
                 "go", "went", "run", "drop", "flag:1"):
        assert words.BAD_BUTTON in town.tap(ME, data)
    assert len(town.sent) == before


@pytest.mark.parametrize("data", ["scene:999", "item:999", "buy:999", "grab:999", "train:999", "coach:999", "flag:999"])
def test_buttons_for_things_that_do_not_exist(data):
    town = town_with()
    if data.startswith("scene"):
        tap(town, "drop")
    assert tap(town, data) in (words.REFUSED["unknown_thing"], words.REFUSED["unknown_scene"])


# ---- by text

def test_a_whole_operation_by_text():
    town = Town()
    town.dm(ME, "/start")
    town.store.run("UPDATE players SET coins=5000")
    answer(town, {"other": True}, {"goal": True, "scene": scene_id(town.store)})
    town.dm(ME, "می‌خوام بانک رو بزنم")
    assert BANK in town.sent[-1].text
    answer(town, {"move": "buy", "thing": {"type": "tool", "name": "موتور"}, **ENDS})
    town.dm(ME, "یه موتور می‌خرم")
    offer = town.sent[-1]
    assert "موتور" in offer.text and fa(200) in offer.text and me(town)["coins"] == 5000
    moto = ref(town.store, "موتور")[1:]
    assert f"buy:{moto}" in town.buttons(offer)
    town.tap(ME, f"buy:{moto}", chat=ME, message_id=offer.message_id if isinstance(offer, Edit) else 1)
    assert me(town)["coins"] == 4800
    equip(town, 3)
    town.store.run("UPDATE skills SET level=3 WHERE thing_id=?", int(ref(town.store, "زور")[1:]))
    tap(town, "go")
    words_ = ("لباس نگهبان", "سوسک رو می‌ندازم", "دوربین رو رنگ", "با موتور", "کیسه‌ها رو کول می‌کنم")
    uses = [{"obstacle": n + 1, "with": ref(town.store, name), "words": words_[n]}
            for n, name in enumerate((*TOOLS, "زور"))]
    answer(town, {"uses": uses, "idea": None, **ENDS})
    town.dm(ME, "لباس نگهبان می‌پوشم، سوسک رو می‌ندازم، دوربین رو رنگ می‌کنم، کیسه‌ها رو کول می‌کنم و با موتور می‌رم")
    assert "شد!" in town.sent[-1].text and me(town)["coins"] == 4800 + 1100


def test_a_new_scene_is_announced():
    town = Town()
    answer(town, draft())
    town.dm(ME, "فانوس دریایی رو می‌دزدم")
    assert words.NEW_SCENE in town.sent[-1].text and "دزدیدن فانوس دریایی" in town.sent[-1].text


def test_a_plan_command_with_a_text_is_a_goal_too():
    town = Town()
    answer(town, {"goal": True, "scene": scene_id(town.store)})
    town.dm(ME, "/plan می‌خوام بانک رو بزنم")
    assert job(town) is not None


def test_a_text_with_a_nickname_still_goes_to_the_other_player():
    town = town_with()
    town.dm(21, "/start")
    town.now += 86400 + 1
    town.dm(ME, f"جیب #{town.player(21)['nickname']} رو می‌زنم")
    town.tick(600)  # no answer
    assert town.referee.plans and "It worked!" in texts(town.sent)


def test_without_a_model_the_buttons_are_shown():
    town = Town()
    town.dm(ME, "می‌خوام بانک رو بزنم")
    assert any(d.startswith("scene:") for d in last_buttons(town)) and me(town)["energy"] == 10
    town = town_with()
    town.dm(ME, "نگهبان رو می‌پام")
    assert "scout" in last_buttons(town) and me(town)["energy"] == 10


def test_small_talk_gets_an_answer():
    town = Town()
    answer(town, {"goal": False, "reply": "سلام رفیق"})
    town.dm(ME, "امروز هوا چطوره؟")
    assert "سلام رفیق" in town.sent[-1].text
    answer(town, {"goal": False})
    town.dm(ME, "؟!")
    assert town.sent[-1].text


def test_refused_texts_say_why():
    town = Town()
    answer(town, {"allowed": False})
    town.dm(ME, "بد")
    assert town.sent[-1].text == words.REJECTED
    town.dm(ME, "@someone")
    assert town.sent[-1].text == words.REFUSED["empty"]


def test_a_restart_explains_a_text_that_got_no_answer():
    town = town_with()
    town.store.run("INSERT INTO waiting VALUES(?, 5)", me(town)["id"])
    again = Town(store=town.store, start=town.now)
    again.run(again.app.recover())
    assert again.sent == [Edit(ME, 5, words.RESTARTED)]
    assert town.store.one("SELECT COUNT(*) FROM waiting")[0] == 0


# ---- the chase

def chased(count=3):
    town = town_with()
    equip(town, count)
    tap(town, "went")
    assert "run" in last_buttons(town) and me(town)["coins"] == 5000
    assert "دوربین" in town.sent[-1].text if count < 3 else True
    return town


def test_a_chase_can_be_answered_by_text():
    town = chased()
    answer(town, {"idea": True, **ENDS})
    town.dm(ME, "می‌پرم تو کانال آب")
    assert "شد!" in town.sent[-1].text and me(town)["coins"] == 6000


def test_a_chase_can_be_run_by_a_button():
    town = chased()
    tap(town, "run")
    assert me(town)["coins"] == 6000
    assert tap(town, "run") == words.REFUSED["no_job"]


def test_being_caught_offers_the_escape_from_jail():
    town = chased()
    town.app.rng = Dice(0, 1)
    tap(town, "run")
    assert words.JAILED in town.sent[-1].text and "escape" in last_buttons(town)
    assert me(town)["coins"] == 5500


def test_a_chase_ends_by_itself_also_after_a_restart():
    town = chased()
    assert not town.tick(599)
    again = Town(store=town.store, start=town.now)
    ends = again.tick(1)
    assert ends and ends[-1].chat_id == ME and me(town)["coins"] == 6000
    assert not again.tick(1)


def test_a_near_miss_says_that_the_police_noticed():
    town = town_with()
    equip(town)
    town.store.run("UPDATE skills SET level=3 WHERE player_id=?", me(town)["id"])
    town.app.rng = Dice(1, 1)
    tap(town, "went")
    text = town.sent[-1].text
    assert "یه امتیاز کم" in text and "پلیس بو برد" in text and fa(1000) in text
    assert words.MISSED_BY.format(fa(1)) not in text and "❌" not in text
    assert "run" in last_buttons(town) and job(town).state == "chase"
    tap(town, "run")
    assert me(town)["coins"] == 6000


def test_the_player_is_told_about_the_pay_for_writing():
    town = town_with()
    equip(town)
    tap(town, "go")
    assert "۱۰٪" in town.sent[-1].text and "went" in last_buttons(town)
    answer(town, {"uses": [], "ideas": [], **ENDS})
    town.app.rng = Dice(5, 5)
    town.dm(ME, "می‌رم تو")
    assert words.WRITTEN_PAID in town.sent[-1].text


def test_going_without_writing_shows_no_pay_for_writing():
    town = town_with()
    equip(town)
    tap(town, "went")
    assert words.WRITTEN_PAID not in town.sent[-1].text


def test_the_jobs_key_during_a_chase():
    town = chased()
    town.dm(ME, words.KEY_JOBS)
    assert "run" in last_buttons(town)
    tap(town, "scout")
    assert tap(town, "scout") == words.REFUSED["in_chase"]


def test_a_tick_leaves_a_chase_that_the_referee_is_reading():
    town = chased()
    town.store.busy.add(me(town)["id"])
    assert not town.tick(700)


# ---- looking after the city

def test_a_reported_scene_reaches_the_owner_who_can_remove_it():
    town = Town(owner_id=99)
    answer(town, draft())
    town.dm(ME, "فانوس دریایی")
    scene = job(town).scene_id
    assert f"flag:{scene}" in last_buttons(town)
    assert tap(town, f"flag:{scene}") == words.REPORTED
    notice = [m for m in town.sent if m.chat_id == 99][-1]
    assert "دزدیدن فانوس دریایی" in notice.text and f"/drop {scene}" in notice.text
    town.dm(99, "/scenes")
    assert "دزدیدن فانوس دریایی" in town.sent[-1].text
    town.dm(99, f"/drop {scene}")
    assert town.sent[-1].text == words.OWNER_DONE
    assert town.store.one("SELECT hidden FROM scenes WHERE id=?", scene)[0] == 1
    town.dm(99, "/drop x")
    assert town.sent[-1].text == words.OWNER_UNKNOWN


def test_only_the_owner_can_remove_a_scene():
    town = Town(owner_id=99)
    town.dm(ME, "/drop 1")
    assert town.sent[-1].text == words.HELP
    assert town.store.one("SELECT hidden FROM scenes WHERE id=1")[0] == 0


def test_stats_count_operations():
    town = town_with(owner_id=ME)
    equip(town)
    tap(town, "went")
    town.dm(ME, "/stats")
    assert words.operation_stats(1, 1) in town.sent[-1].text


def test_a_big_operation_is_news():
    town = town_with(news_channel_id=-500)
    equip(town)
    tap(town, "went")
    assert any(m.chat_id == -500 for m in town.sent)


def test_going_back_to_the_card_cancels_the_final_plan():
    town = town_with()
    tap(town, "go")
    tap(town, "card")
    answer(town, {"move": "scout", **ENDS})
    town.dm(ME, "نگهبان رو می‌پام")
    assert "step" in town.referee.asked[-1][1] and me(town)["energy"] == 9


@pytest.mark.parametrize("prepare", [lambda town: tap(town, "go"), lambda town: (equip(town, 3), tap(town, "went"))])
def test_a_number_sign_in_a_final_plan_or_an_escape_is_just_text(prepare):
    town = town_with()
    prepare(town)
    town.dm(ME, "با پلاک #۱۲ می‌رم تو")
    assert town.referee.plans == [] and town.referee.asked


def test_a_refused_step_leads_back_to_the_card():
    town = town_with()
    answer(town, {"allowed": False})
    town.dm(ME, "بد")
    assert town.sent[-1].text == words.REJECTED and "card" in last_buttons(town)


def test_two_ticks_at_once_end_each_chase_once():
    town = Town()
    for tg_id in (20, 21):
        town.dm(tg_id, "/start")
        town.tap(tg_id, f"scene:{scene_id(town.store)}", chat=tg_id)
        give(town.store, town.player(tg_id)["id"], *TOOLS[:3])
        town.tap(tg_id, "went", chat=tg_id)
    town.now += 600

    async def slow(message):
        await asyncio.sleep(0.005)
        return await town.out(message)
    town.app.out = slow
    before, rolled = len(town.sent), len(town.rolled)

    async def twice():
        await asyncio.gather(town.app.tick(), town.app.tick())
    asyncio.run(twice())
    late = [m.chat_id for m in town.sent[before:] if m.text.startswith(words.TOO_LATE)]
    assert sorted(late) == [20, 21] and len(town.rolled) - rolled == 4


def test_the_card_says_which_training_a_big_job_needs():
    town = town_with()
    assert "زور سطح ۳" in town.sent[-1].text and "تمرین" in town.sent[-1].text


def test_every_button_is_short():
    labels = [value for name, value in vars(words).items() if name.startswith("BUTTON_") and isinstance(value, str)]
    labels += [words.coach_button(2000), words.train_button("زبون‌بازی")]
    assert [label for label in labels if len(label) > 22] == []


def test_the_card_says_what_a_tick_means():
    town = town_with()
    equip(town, 1)
    tap(town, "card")
    assert words.TICK_MEANS in town.sent[-1].text
    assert words.TICK_MEANS not in town_with().sent[-1].text


def test_training_keeps_the_job_open():
    town = town_with()
    town.now += 6 * DAY
    tap(town, f"train:{ref(town.store, 'زور')[1:]}")
    town.now += 6 * DAY
    assert job(town) is not None


def test_a_twenty_says_why_the_reward_is_double():
    town = town_with()
    equip(town)
    town.app.rng = Dice(5, 5)
    tap(town, "go")
    tap(town, "went")
    assert words.LEGEND in town.sent[-1].text and "دو برابر" in town.sent[-1].text


def test_the_card_shows_what_the_player_carries_for_no_known_obstacle():
    town = town_with()
    cart = world.add_thing(town.store, "tool", "گاری دستی", 1, False, False)
    town.store.run("INSERT INTO tools(player_id, thing_id, uses) VALUES(?,?,3)", me(town)["id"], cart)
    tap(town, "card", 1)
    assert "🎒 همراهته: گاری دستی" in town.sent[-1].text


def test_advice_about_an_open_job_has_the_button_for_the_final_plan():
    town = town_with()
    answer(town, {"move": "none", "reply": "این نقشه‌ی نهاییه."})
    town.dm(ME, "اول می‌رم تو، بعد در می‌رم")
    assert [b.data for row in town.sent[-1].buttons for b in row] == ["go", "card"]


# ---- a whole plan sent too early

PLAN = "لباس نگهبان می‌پوشم و با موتور می‌رم"


def sent_early(text=PLAN):
    town = town_with()
    answer(town, {"move": "none", "plan": True, "reply": ""})
    town.dm(ME, text)
    return town


def test_an_early_plan_gets_one_button_that_runs_the_same_text():
    town = sent_early()
    offer = town.sent[-1]
    assert offer.text == words.EARLY_PLAN and me(town)["energy"] == 10
    button = f"early:{job(town).id}:1"
    assert town.buttons(offer) == [button]
    answer(town, {"uses": [], "ideas": [], **ENDS})
    town.app.rng = Dice(5, 5)
    tap(town, button)
    assert town.referee.asked[-1][1]["plan"] == PLAN and me(town)["energy"] == 8
    assert words.WRITTEN_PAID in town.sent[-1].text
    assert tap(town, button) == words.REFUSED["old_plan"]


def test_the_early_plan_button_works_after_a_restart():
    town = sent_early()
    button = town.buttons(town.sent[-1])[0]
    again = Town(store=town.store, start=town.now)
    answer(again, {"uses": [], "ideas": [], **ENDS})
    again.tap(ME, button, chat=ME)
    assert again.referee.asked[-1][1]["plan"] == PLAN and me(again)["energy"] == 8


def test_the_early_plan_button_keeps_the_text_when_there_is_no_energy():
    town = sent_early()
    button = town.buttons(town.sent[-1])[0]
    town.store.run("UPDATE players SET energy=1, energy_at=?", town.now)
    tap(town, button)
    assert town.sent[-1].text.startswith(words.REFUSED["no_energy"])
    assert job(town).early == PLAN


def test_a_plan_over_the_limit_is_told_to_be_shortened():
    town = sent_early("می‌رم تو " * 70)
    assert town.sent[-1].text == words.LONG_PLAN and town.buttons(town.sent[-1]) == ["card"]


# ---- the job is gone when the answer comes (found by scripts/load.py on 2026-12-25)

def dropped_meanwhile(town):
    ops.drop(town.store, me(town)["id"], town.now)


def assert_no_job_is_told(town):
    last = town.sent[-1]
    assert words.REFUSED["no_job"] in last.text and "jobs" in town.buttons(last)


@pytest.mark.parametrize("move", [
    {"move": "scout"}, {"move": "train", "thing": {"type": "skill", "name": "زور"}},
    {"move": "get", "thing": {"type": "tool", "name": "زور", "cost": 0}}])  # a skill is no tool: unclear
def test_a_job_that_was_dropped_while_the_referee_thought(move):
    town = town_with()
    waiting = town.app._wait_with_progress

    async def then_dropped(*args, **options):
        reply = await waiting(*args, **options)
        dropped_meanwhile(town)
        return reply

    town.app._wait_with_progress = then_dropped
    answer(town, move | ENDS)
    town.dm(ME, "می‌رم ببینم چه خبره")
    assert_no_job_is_told(town)
    if move["move"] == "get":
        assert isinstance(town.sent[-1], Edit)  # in place of "the referee is reading it"


def test_a_job_that_was_dropped_while_the_dice_fell():
    town = town_with()
    town.app._daily_progress = lambda player_id, key: dropped_meanwhile(town)
    tap(town, "scout")
    assert_no_job_is_told(town)
    assert town.sent[-1].text != words.REFUSED["no_job"]  # what the player found out is told too


def test_a_job_that_was_dropped_while_several_moves_ran():
    town = town_with()
    town.app._daily_progress = lambda player_id, key: dropped_meanwhile(town) if job(town) else None
    answer(town, {"plan": False, "moves": [{"move": "scout", "obstacle": place, **ENDS} for place in (1, 2)], "reply": ""})
    town.dm(ME, "دو بار می‌رم سر و گوش آب بدم")
    assert last_buttons(town)[0].startswith("all:")
    tap(town, last_buttons(town)[0])
    assert_no_job_is_told(town)
