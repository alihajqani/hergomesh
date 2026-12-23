import asyncio
import json

import pytest

from fakes import Dice, FakeReferee
from hergomesh import judge
from hergomesh.bot import texts
from hergomesh.game import body, freetext, operations as ops, world
from hergomesh.game.errors import Refused
from test_operations import BANK, NOW, give, ready, ref, scene_id, world_with_job

DAY = 86400
ENDS = {"success_text": "شد!", "fail_text": "نشد!"}


def play(how, store, me, text, *answers, dice=None, now=NOW, during=None, throw=None):
    referee = FakeReferee(during=during)
    referee.answers = [{"allowed": True} | answer if isinstance(answer, dict) else answer for answer in answers]
    options = {"throw": throw} if throw else {}
    reply = asyncio.run(how(store, referee, me, text, lambda: now, dice or Dice(), **options))
    reply.referee = referee
    return reply


def idle():
    store, me = world_with_job()
    ops.drop(store, me, NOW)
    store.run("UPDATE players SET energy=10, energy_at=? WHERE id=?", NOW, me)
    return store, me


def refused(code, *args, **kwargs):
    with pytest.raises(Refused) as error:
        play(*args, **kwargs)
    assert error.value.code == code


def draft(title="دزدیدن فانوس دریایی"):
    solutions = [{"type": "tool", "name": "زیردریایی کوچیک", "cost": 5, "vehicle": True, "strong": True},
                 {"type": "secret", "text": "فانوس‌بان خوابه"}]
    return {"goal": True, "scene": None, "draft": {
        "title": title, "line": "ته اسکله", "kind": "theft", "tier": 2,
        "obstacles": [{"name": "موج", "solutions": solutions}, {"name": "فانوس‌بان", "solutions": solutions}]}}


# ---- goals

def test_a_goal_opens_a_scene_of_the_city():
    store, me = idle()
    bank = scene_id(store)
    reply = play(freetext.goal, store, me, "می‌خوام بانک رو بزنم", {"goal": True, "scene": bank})
    assert (reply.status, reply.job.card["title"]) == ("started", BANK)
    assert store.player(me)["energy"] == 10
    offered = reply.referee.asked[0][1]
    assert bank in [scene["id"] for scene in offered["city"]] and len(offered["examples"]) == 2


def test_a_goal_nobody_had_before_becomes_a_scene_for_everyone():
    store, me = idle()
    reply = play(freetext.goal, store, me, "فانوس دریایی رو می‌دزدم", draft())
    assert reply.status == "started" and reply.new
    row = store.one("SELECT * FROM scenes ORDER BY id DESC")
    assert (row["title"], row["player_id"]) == ("دزدیدن فانوس دریایی", me)
    assert world.find_thing(store, "tool", "زیردریایی کوچیک")["vehicle"] == 1


def test_three_new_scenes_a_day():
    store, me = idle()
    for number in range(4):
        text = "یه فکر تازه"
        if number == 3:
            refused("scene_limit", freetext.goal, store, me, text, draft("شماره سه"))
            break
        play(freetext.goal, store, me, text, draft(f"کار {'ابجد'[number]}"))
        ops.drop(store, me, NOW)
    assert play(freetext.goal, store, me, "فردا", draft("فردا"), now=NOW + DAY).status == "started"


def test_small_talk_is_free_five_times_a_day():
    store, me = idle()
    for _ in range(5):
        assert play(freetext.goal, store, me, "سلام", {"goal": False, "reply": "سلام!"}).text == "سلام!"
    assert store.player(me)["energy"] == 10
    play(freetext.goal, store, me, "سلام", {"goal": False, "reply": "سلام!"})
    assert store.player(me)["energy"] == 9
    play(freetext.goal, store, me, "سلام", {"goal": False, "reply": "سلام!"}, now=NOW + DAY)
    assert store.player(me)["energy"] == 10


def test_a_refused_goal_costs_its_energy():
    store, me = idle()
    assert play(freetext.goal, store, me, "بد", {"allowed": False}).status == "rejected"
    assert store.player(me)["energy"] == 9


def test_without_a_model_a_goal_is_free():
    store, me = idle()
    assert play(freetext.goal, store, me, "بانک").status == "no_model"
    assert store.player(me)["energy"] == 10


def test_a_goal_is_refused_before_the_model_is_asked():
    store, me = world_with_job()
    refused("job_open", freetext.goal, store, me, "بانک")
    store, me = idle()
    refused("empty", freetext.goal, store, me, "@x")
    store.run("UPDATE players SET energy=0 WHERE id=?", me)
    store.run("INSERT INTO chats VALUES(?,?,?)", me, int(NOW // DAY), freetext.FREE_TEXTS)
    refused("no_energy", freetext.goal, store, me, "بانک")


def test_jailed_while_the_model_thinks_costs_nothing():
    store, me = idle()
    jail = lambda: store.run("UPDATE players SET jail_until=? WHERE id=?", NOW + 60, me)
    refused("jail", freetext.goal, store, me, "بانک", {"goal": True, "scene": scene_id(store)}, during=jail)
    assert store.player(me)["energy"] == 10 and ops.current(store, me, NOW) is None
    assert store.busy == set()


def test_two_texts_at_once():
    store, me = idle()
    referee = FakeReferee()
    referee.answers = [{"allowed": True, "goal": True, "scene": scene_id(store)}]

    async def twice():
        return await asyncio.gather(*(freetext.goal(store, referee, me, "بانک", lambda: NOW, Dice())
                                      for _ in range(2)), return_exceptions=True)
    first, second = asyncio.run(twice())
    assert first.status == "started" and second.code == "busy"


# ---- steps

def test_scouting_by_text():
    store, me = world_with_job()
    reply = play(freetext.step, store, me, "با آبدارچی رفیق می‌شم", {"move": "scout", "obstacle": 2, **ENDS})
    assert (reply.status, reply.move, reply.text) == ("stepped", "scout", "شد!")
    assert reply.step.what == "secret" and "سوسک" in reply.step.text


def test_a_failed_step_tells_the_other_ending():
    store, me = world_with_job()
    assert play(freetext.step, store, me, "می‌پام", {"move": "scout", **ENDS}, dice=Dice(1, 2)).text == "نشد!"


def test_the_player_cannot_name_the_price():
    store, me = world_with_job()
    moto = {"type": "tool", "name": "موتور", "cost": 1}
    reply = play(freetext.step, store, me, "یه موتور ۵۰ سکه‌ای می‌خرم", {"move": "buy", "thing": moto, **ENDS})
    assert (reply.move, reply.thing["name"], reply.thing["cost"]) == ("buy", "موتور", 3)


def test_buying_by_text_only_offers_the_thing():
    store, me = world_with_job()
    moto = {"type": "tool", "name": "موتور"}
    play(freetext.step, store, me, "یه موتور می‌خرم", {"move": "buy", "thing": moto, **ENDS})
    assert store.player(me)["coins"] == 5000 and body.tools(store, me) == []
    give(store, me, "موتور")
    refused("have_it", freetext.step, store, me, "یه موتور می‌خرم", {"move": "buy", "thing": moto})


def test_a_new_tool_joins_the_city_only_if_it_is_bought():
    store, me = world_with_job()
    kite = {"type": "tool", "name": "بادبادک غول‌پیکر", "cost": 2, "vehicle": True}
    store.run("UPDATE players SET coins=0 WHERE id=?", me)
    refused("no_coins", freetext.step, store, me, "بادبادک", {"move": "buy", "thing": kite})
    assert world.find_thing(store, "tool", "بادبادک غول‌پیکر") is None
    play(freetext.step, store, me, "بادبادک می‌سازم", {"move": "get", "thing": kite})
    assert [row["name"] for row in body.tools(store, me)] == ["بادبادک غول‌پیکر"]


def test_training_by_text():
    store, me = world_with_job()
    reply = play(freetext.step, store, me, "می‌رم باشگاه، پشت بازو می‌زنم",
                 {"move": "train", "thing": {"type": "skill", "name": "زور"}, **ENDS})
    assert (reply.move, reply.training.progress, reply.thing["name"]) == ("train", 1, "زور")


def test_small_talk_and_refusal_in_a_step():
    store, me = world_with_job()
    assert play(freetext.step, store, me, "چه خبر", {"move": "none", "reply": "خبری نیست"}).status == "chat"
    assert store.player(me)["energy"] == 10
    assert play(freetext.step, store, me, "بد", {"allowed": False}).status == "rejected"
    assert store.player(me)["energy"] == 9


def test_the_model_is_not_told_what_the_player_has_not_seen():
    store, me = world_with_job()
    facts = str(play(freetext.step, store, me, "می‌پام", {"move": "scout"}).referee.asked[0][1])
    assert "دوربین راهرو" not in facts and "وحشت" not in facts


# ---- the final plan

def uses(*pairs):
    return [{"obstacle": number, "with": with_, "words": words} for number, with_, words in pairs]


def test_a_final_plan_is_checked_against_what_the_player_has():
    store, me = world_with_job()
    give(store, me, "لباس نگهبان")
    reply = play(freetext.final, store, me, "لباس نگهبان می‌پوشم و با موتور در می‌رم", {
        "uses": uses((1, ref(store, "لباس نگهبان"), "لباس نگهبان می‌پوشم"), (4, ref(store, "موتور"), "با موتور")), "idea": None, **ENDS})
    assert reply.status == "done" and reply.result.chance == 17  # 20%: ten or more
    assert reply.result.layer == 1


def test_a_listed_solution_wins_over_another_claim_for_the_same_obstacle():
    store, me = world_with_job()
    give(store, me, "لباس نگهبان", "نقاب")
    reply = play(freetext.final, store, me, "لباس و نقاب می‌پوشم", {
        "uses": uses((1, ref(store, "لباس نگهبان"), "لباس"), (1, ref(store, "نقاب"), "نقاب")), **ENDS})
    assert reply.result.marks[0].how == "لباس نگهبان"


def test_a_lazy_plan_does_not_win_with_what_is_in_the_bag():
    store, me = world_with_job()
    give(store, me, "لباس نگهبان")
    reply = play(freetext.final, store, me, "می‌رم تو و پول‌ها رو برمی‌دارم", {
        "uses": uses((1, ref(store, "لباس نگهبان"), "لباس نگهبان"), (4, ref(store, "موتور"), "")), **ENDS})
    assert reply.result.chance == 3  # only a double six


def test_a_text_may_take_the_model_a_while():
    store, me = world_with_job()
    waits = [play(how, store, me, "می‌پام", {"move": "scout", **ENDS}).referee.options[0]["timeout"]
             for how in (freetext.step, freetext.final)]
    assert waits == [freetext.TEXT_SECONDS] * 2 and freetext.TEXT_SECONDS >= 60


def test_a_written_plan_without_a_model_stays_open_for_a_fair_retry():
    store, me = world_with_job()
    ready(store, me)
    energy = store.player(me)["energy"]
    job = ops.current(store, me, NOW)

    reply = play(freetext.final, store, me, "نقشه‌ی بی‌نقص")

    assert reply.status == "no_model" and reply.result is None
    assert store.player(me)["energy"] == energy
    assert ops.current(store, me, NOW).id == job.id
    assert ops.current(store, me, NOW).state == "open"
    assert me not in store.busy
    assert reply.referee.asked  # the request was made, but no fallback dice were rolled


def test_by_hand_needs_no_model():
    store, me = world_with_job()
    ready(store, me)
    result = asyncio.run(freetext.by_hand(store, me, lambda: NOW, Dice()))
    assert (result.chance, result.bonus, result.delta) == (83, 0, 1000)


def test_a_plan_that_the_judge_read_is_paid_for_writing():
    store, me = world_with_job()
    ready(store, me)
    text = "لباس نگهبان می‌پوشم"
    result = play(freetext.final, store, me, text, {"uses": [], "ideas": [], **ENDS}, dice=Dice(5, 5)).result
    assert result.success and result.bonus == result.reward // 11 > 0


def test_a_final_plan_shows_its_odds_and_then_uses_the_dice_of_telegram():
    store, me = world_with_job()
    ready(store, me)
    seen = []

    async def throw(odds):
        seen.append((odds.chance, odds.need, [mark.state for mark in odds.marks], me in store.busy))
        return (1, 1)

    result = play(freetext.final, store, me, "نقشه‌ی بی‌نقص",
                  {"uses": [], "ideas": [], **ENDS}, throw=throw).result
    assert seen == [(3, 12, ["open"] * 5, True)]  # nothing else happens while the dice roll
    assert (result.roll, result.success, result.penalty) == ((1, 1), False, "jail")
    assert me not in store.busy


def test_only_a_step_that_needs_luck_rolls_the_dice():
    store, me = world_with_job()
    needs = []

    async def throw(odds):
        needs.append(odds.need)
        return (6, 6)

    play(freetext.step, store, me, "باشگاه", {"move": "train", "thing": {"type": "skill", "name": "زور"}, **ENDS},
         throw=throw)
    reply = play(freetext.step, store, me, "می‌پام", {"move": "scout", **ENDS}, dice=Dice(0, 0), throw=throw)
    assert needs == [6] and reply.step.ok and reply.step.roll == (6, 6)


def test_a_scout_with_nothing_left_to_find_rolls_no_dice(monkeypatch):
    store, me = world_with_job()
    monkeypatch.setattr(ops, "_to_find", lambda *args: None)
    thrown = []

    async def throw(odds):
        thrown.append(odds)
        return (6, 6)

    refused("nothing_left", freetext.step, store, me, "می‌پام", {"move": "scout", **ENDS}, throw=throw)
    assert thrown == []


def test_a_refused_final_plan_costs_its_energy():
    store, me = world_with_job()
    assert play(freetext.final, store, me, "بد", {"allowed": False}).status == "rejected"
    assert store.player(me)["energy"] == 8 and ops.current(store, me, NOW).state == "open"


# ---- the chase

def chased():
    store, me = world_with_job()
    ops.go(store, me, ready(store, me, 3), None, ("برد", "باخت"), 1, NOW, Dice())
    return store, me


def test_an_escape_by_text():
    store, me = chased()
    result = play(freetext.escape, store, me, "می‌پرم تو کانال آب", {"idea": True, **ENDS}).result
    assert (result.chance, result.caught, result.delta) == (58, False, 1000) and "شد!" in result.story


def test_a_refused_escape_leaves_the_chase_open():
    store, me = chased()
    assert play(freetext.escape, store, me, "بد", {"allowed": False}).status == "rejected"
    assert ops.current(store, me, NOW).state == "chase"


def test_running_without_a_word():
    store, me = chased()
    assert asyncio.run(freetext.run(store, ops.current(store, me, NOW), lambda: NOW, Dice())).chance == 42
    refused("no_job", freetext.escape, store, me, "می‌دوم")


def test_a_draft_with_a_known_title_opens_the_scene_that_exists():
    store, me = idle()
    count = lambda: store.one("SELECT COUNT(*) FROM scenes")[0]
    before = count()
    reply = play(freetext.goal, store, me, "بانک", draft(BANK.replace(" ", "\u200c")))
    assert (count(), reply.new, reply.job.scene_id) == (before, False, scene_id(store))


def test_training_by_text_keeps_the_job_open():
    store, me = world_with_job()
    play(freetext.step, store, me, "باشگاه", {"move": "train", "thing": {"type": "skill", "name": "زور"}, **ENDS},
         now=NOW + 6 * DAY)
    assert ops.current(store, me, NOW + 12 * DAY) is not None


def test_advice_knows_what_the_market_of_this_job_sells():
    store, me = world_with_job()
    asked = play(freetext.step, store, me, "با چی ببرمش؟", {"move": "none", "reply": "یه چیزی بخر."}).referee.asked
    _, facts = asked[0]
    job = ops.current(store, me, NOW)
    assert facts["market"] == [thing["name"] for thing in ops.shelf(store, job)]


def test_a_long_reply_ends_with_a_whole_sentence():
    reply = "این حرفا رو تو دفتر خاطراتت بنویس. " * 12
    parsed = judge.parse_step([0])(json.dumps({"allowed": True, "move": "none", "reply": reply}))
    assert 100 < len(parsed["reply"]) <= 300 and parsed["reply"].endswith("بنویس.")
    words = judge.parse_step([0])(json.dumps({"allowed": True, "move": "none", "reply": "کلمه " * 100}))
    assert words["reply"].endswith("کلمه…")


def test_the_prompts_name_the_real_button_for_the_final_plan():
    assert texts.BUTTON_GO in judge.STEP_PROMPT and "بزن بریم" not in judge.STEP_PROMPT


def test_of_several_clever_ideas_the_first_that_helps_counts():
    store, me = world_with_job()
    give(store, me, "لباس نگهبان")
    plan = "لباس نگهبان می‌پوشم، کلید رو با آهنربا از جیبش می‌کشم و قاطی کارناوال در می‌رم"
    marks = play(freetext.final, store, me, plan, {
        "uses": uses((1, ref(store, "لباس نگهبان"), "لباس نگهبان می‌پوشم")),
        "ideas": [{"obstacle": 1, "words": "لباس نگهبان"}, {"obstacle": 2, "words": "کلید رو با آهنربا"},
                  {"obstacle": 4, "words": "قاطی کارناوال"}], **ENDS}).result.marks
    assert [mark.state for mark in marks][:2] == ["solved", "idea"]
    assert [mark.state for mark in marks].count("idea") == 1  # only one counts


# ---- a whole plan sent as a step

WHOLE = "ساعت دو می‌رم تو، کلید رو برمی‌دارم و با موتور در می‌رم"


def early(store, me, text=WHOLE, **options):
    return play(freetext.step, store, me, text, {"move": "none", "plan": True, "reply": ""}, **options)


def test_a_whole_plan_sent_as_a_step_is_kept_with_the_job():
    store, me = world_with_job()
    reply = early(store, me)
    job = ops.current(store, me, NOW)
    assert (reply.status, job.early, job.plans, reply.job.plans) == ("early", WHOLE, 1, 1)
    assert store.player(me)["energy"] == 10 and not store.one("SELECT 1 FROM chats")
    assert ops.early_plan(store, me, job.id, 1, NOW) == WHOLE


def test_a_plan_over_the_limit_is_not_kept():
    store, me = world_with_job()
    reply = early(store, me, "می‌رم تو " * 70)
    assert reply.status == "long_plan" and ops.current(store, me, NOW).early is None
    assert len(reply.referee.asked[0][1]["step"]) == freetext.PLAN_LIMIT


def test_the_step_reads_a_plan_longer_than_a_short_text():
    store, me = world_with_job()
    text = "می‌رم تو " * 40  # longer than the 300 characters of other texts
    assert early(store, me, text).job.early == text.strip()


def old_button(store, me, job_id, number):
    with pytest.raises(Refused) as error:
        ops.early_plan(store, me, job_id, number, NOW)
    assert error.value.code == "old_plan"


def test_the_button_of_an_older_plan_no_longer_works():
    store, me = world_with_job()
    early(store, me)
    job = early(store, me, "یه نقشه‌ی دیگه").job
    old_button(store, me, job.id, 1)
    assert ops.early_plan(store, me, job.id, 2, NOW) == "یه نقشه‌ی دیگه"


def test_the_button_of_a_dropped_job_does_not_run_in_the_next_one():
    store, me = world_with_job()
    first = early(store, me).job
    ops.drop(store, me, NOW)
    old_button(store, me, first.id, 1)
    second = ops.start(store, me, scene_id(store), NOW)
    early(store, me)
    old_button(store, me, first.id, 1)
    assert ops.early_plan(store, me, second.id, 1, NOW) == WHOLE


def test_the_button_is_gone_once_the_job_was_carried_out():
    store, me = world_with_job()
    job = early(store, me).job
    ready(store, me)
    ops.go(store, me, {}, None, ("برد", "باخت"), 1, NOW, Dice(0, 1, 99))  # lost, the job stays open
    old_button(store, me, job.id, 1)
