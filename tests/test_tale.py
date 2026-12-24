"""The second step of the proposal: told beat by beat, several moves in one text, a door after a loss."""

import asyncio
import json

import pytest

from fakes import Dice, FakeReferee
from hergomesh import judge
from hergomesh.bot import texts as words
from hergomesh.bot.controller import Send
from hergomesh.game import body, freetext, operations as ops
from hergomesh.game.rules import fa
from hergomesh.game.tale import THROUGH
from hergomesh.referee import REFUSED
from test_doors import BREAKOUT, LOCKSMITH
from test_freetext import ENDS, play
from test_operations import NOW, job, ready, ref, world_with_job
from test_screens import ME, answer, equip, last_buttons, me as player, tap, town_with

TALE = {"open": "ساعت دو بود", "end": "تموم.", "noisy": "گرفت، ولی همسایه بیدار شد.", "lines": [
    {"obstacle": n, "win": f"برد {n}.", "lose": f"باخت {n}."} for n in range(1, 6)]}
NAMES = ("لباس نگهبان", "سوسک پلاستیکی", "اسپری رنگ", "موتور", "زور")
QUOTES = ("لباس می‌پوشم", "سوسک می‌ندازم", "دوربین رو رنگ", "با موتور", "کیسه‌ها رو کول")
PLAN = "، ".join(QUOTES)


def final(count=5, dice=None, store_me=None, **more):
    """A plan that solves this many obstacles of the bank, told in beats."""
    store, me = store_me or world_with_job()
    ready(store, me, count)
    uses = [{"obstacle": n + 1, "with": ref(store, NAMES[n]), "words": QUOTES[n]} for n in range(count)]
    seen = []

    async def throw(odds):
        seen.append(odds)
        return None
    reply = play(freetext.final, store, me, PLAN, {"uses": uses, "ideas": [], **TALE, **more}, dice=dice, throw=throw)
    return store, me, reply, seen[0]


# ---- told in beats

def test_a_full_win_stops_before_the_last_obstacle_and_goes_on_after_the_dice():
    _, _, reply, odds = final()
    assert (odds.open, odds.told) == ("ساعت دو بود.", {0: "برد 1.", 1: "برد 2.", 2: "برد 3.", 4: "برد 5."})
    assert reply.result.story == "ساعت دو بود. برد 1. برد 2. برد 3. برد 5. برد 4. تموم."
    assert reply.result.before == "ساعت دو بود. برد 1. برد 2. برد 3. برد 5."


def test_a_loss_breaks_at_the_first_obstacle_that_was_not_solved():
    _, _, reply, odds = final(2, Dice(0, 1, 99))
    assert odds.told == {0: "برد 1.", 1: "برد 2."}
    assert reply.result.story == "ساعت دو بود. برد 1. برد 2. باخت 3."


def test_a_full_plan_that_loses_breaks_at_the_last_obstacle():
    assert final(5, Dice(0, 1, 99))[2].result.story.endswith("برد 5. باخت 4.")


def test_a_win_with_an_open_obstacle_ends_with_the_noise_that_brought_the_police():
    store, me, reply, _ = final(4)
    assert reply.result.chase and reply.result.story == "ساعت دو بود. برد 1. برد 2. برد 3. گرفت، ولی همسایه بیدار شد."
    assert job(store, me).chase["story"] == reply.result.story


def test_a_win_with_an_open_obstacle_is_never_told_as_a_loss():
    _, _, reply, _ = final(4, noisy="")
    assert "باخت" not in reply.result.story and "کیسه‌های سکه" in reply.result.story
    assert reply.result.story.endswith(THROUGH)


# the model tells the getaway (4) after the bags (5), as it happens
IN_TIME = [TALE["lines"][n] for n in (0, 1, 2, 4, 3)]


def test_the_story_goes_in_the_order_of_the_events_and_not_of_the_card():
    _, _, reply, odds = final(5, lines=IN_TIME)
    assert reply.result.story == "ساعت دو بود. برد 1. برد 2. برد 3. برد 5. برد 4. تموم."
    assert list(odds.told) == [0, 1, 2, 4]
    assert final(5, Dice(0, 1, 99), lines=IN_TIME)[2].result.story.endswith("برد 5. باخت 4.")
    shown = words.operation_rolling(odds)
    assert shown.index("برد 5.") < shown.index("موتور")  # the screen reads in the same order


def test_the_getaway_comes_last_even_when_the_model_tells_it_too_early():
    _, _, reply, odds = final(5)  # the card of the bank has the motorbike before the bags, and so has TALE
    assert reply.result.story == "ساعت دو بود. برد 1. برد 2. برد 3. برد 5. برد 4. تموم."
    assert reply.result.broke == 3 and list(odds.told) == [0, 1, 2, 4]


def test_the_screen_says_where_a_plan_was_lost():
    result = final(2, Dice(0, 1, 99))[2].result
    assert f"کار سر این خراب شد: {result.marks[2].name}" in words.operation_result(result)
    old = final(2, Dice(0, 1, 99), lines=[], **ENDS)[2].result  # two endings, no beats
    assert old.broke is None and "کار سر این" not in words.operation_result(old)


def test_a_line_that_is_missing_from_the_order_comes_last():
    _, _, reply, _ = final(5, Dice(0, 1, 99), lines=IN_TIME[:4])
    assert reply.result.story.startswith("ساعت دو بود. برد 1. برد 2. برد 3. برد 5. ") and "برد 4" not in reply.result.story


def test_the_door_and_the_chase_name_the_obstacle_where_the_story_broke():
    store, me, reply, _ = final(0, Dice(0, 1, 99), lines=[TALE["lines"][n] for n in (2, 0, 1, 3, 4)])
    assert reply.result.story == "ساعت دو بود. باخت 3." and reply.result.broke == 2
    referee = FakeReferee()
    referee.answers = [{"allowed": True} | DOOR]
    assert asyncio.run(freetext.door(store, referee, me, reply.result, PLAN, lambda: NOW))
    assert referee.asked[0][1]["broke_at"] == job(store, me).card["obstacles"][2]["name"]
    won = final(3, lines=IN_TIME)[2].result
    assert won.chase and won.broke == 4 and f"از پس این برنیومدی: {won.marks[4].name}" in words.operation_result(won)


def test_one_short_tells_all_and_then_the_siren():
    _, _, reply, _ = final(5, Dice(1, 1))
    assert reply.result.near and "برد 5." in reply.result.story and TALE["end"] not in reply.result.story


def test_a_missing_line_does_not_stop_the_story():
    _, _, reply, _ = final(2, Dice(0, 1, 99), lines=TALE["lines"][:1])
    assert reply.result.story.startswith("ساعت دو بود. برد 1. ") and "دوربین راهرو" in reply.result.story


def test_an_answer_needs_lines_or_both_endings():
    read = judge.parse_final(PLAN)
    old = read(json.dumps({"allowed": True, "uses": [], **ENDS}))
    assert old["tale"] is None and old["success_text"] == "شد!"
    for bad in ({"lines": []}, {"lines": "x"}, {"lines": [{"obstacle": 1}]}, {"lines": [{"obstacle": "1", "win": "a", "lose": "b"}]}):
        with pytest.raises(ValueError):
            read(json.dumps({"allowed": True, "uses": [], **bad}))


def test_the_screen_shows_the_beats_above_the_dice_and_only_the_rest_below():
    town = town_with()
    equip(town, 5)
    uses = [{"obstacle": n + 1, "with": ref(town.store, NAMES[n]), "words": QUOTES[n]} for n in range(5)]
    tap(town, "go")
    answer(town, {"uses": uses, "ideas": [], **TALE})
    town.dm(ME, PLAN)
    above, below = town.sent[-2:]
    assert above.text.startswith("🎬 ساعت دو بود.") and "برد 5." in above.text and "برد 4." not in above.text
    assert "✅ کیسه‌های سکه که هرکدوم بیست کیلوئه" in above.text  # the chance must stay understandable
    assert "برد 4. تموم." in below.text and "برد 1." not in below.text
    saved = town.store.one("SELECT story FROM actions ORDER BY id DESC")["story"]
    assert "برد 1." in saved and "برد 5." in saved  # what others read is the whole story


def test_after_the_chase_only_the_new_part_is_told():
    town = town_with()
    equip(town, 4)
    uses = [{"obstacle": n + 1, "with": ref(town.store, NAMES[n]), "words": QUOTES[n]} for n in range(4)]
    tap(town, "go")
    answer(town, {"uses": uses, "ideas": [], **TALE})
    town.dm(ME, PLAN)
    answer(town, {"idea": True, **ENDS})
    town.dm(ME, "می‌پرم تو کانال آب")
    assert "شد!" in town.sent[-1].text and "برد 1." not in town.sent[-1].text


# ---- the storyteller

def test_the_model_gets_a_spice_and_the_last_stories():
    store, me, reply, _ = final(2, Dice(0, 1, 99))
    first = reply.referee.asked[0][1]
    assert first["spice"] in judge.SPICES and first["recent"] == []
    store.run("UPDATE players SET energy=10")
    again = play(freetext.final, store, me, PLAN, {"uses": [], "ideas": [], **TALE}).referee.asked[0][1]
    assert again["recent"] == [reply.result.story]


def test_a_hidden_story_is_no_example():
    store, me, _, _ = final(2, Dice(0, 1, 99))
    store.run("UPDATE actions SET hidden=1")
    store.run("UPDATE players SET energy=10")
    assert play(freetext.final, store, me, PLAN, {"uses": [], **TALE}).referee.asked[0][1]["recent"] == []


def test_a_step_after_a_loss_hears_how_it_ended():
    store, me, reply, _ = final(2, Dice(0, 1, 99))
    facts = play(freetext.step, store, me, "به سرهنگ پول می‌دم", {"move": "none", "reply": "باشه"}).referee.asked[0][1]
    assert facts["last_story"] == reply.result.story
    store, me = world_with_job()
    assert "last_story" not in play(freetext.step, store, me, "می‌پام", {"move": "scout"}).referee.asked[0][1]


# ---- several moves

MAMAD = {"move": "buy", "obstacle": 2, "thing": LOCKSMITH, "alias": "ممد", "success_text": "ممد اومد.", "fail_text": "نیومد."}
MOTO = {"move": "get", "thing": {"type": "tool", "name": "موتور"}, **ENDS}
LOOK = {"move": "scout", "obstacle": 1, "success_text": "گوش داد.", "fail_text": "نشنید."}
TEXT = "ممد رو می‌برم، یه موتور جور می‌کنم و سروان رو می‌پام"


def several(town, *moves):
    answer(town, {"plan": False, "moves": list(moves), "reply": ""})
    town.dm(ME, TEXT)
    return town.sent[-1]


def test_one_move_in_the_list_is_played_as_before():
    store, me = world_with_job(BREAKOUT)
    reply = play(freetext.step, store, me, TEXT, {"moves": [LOOK]})
    assert (reply.status, reply.move) == ("stepped", "scout")
    assert play(freetext.step, store, me, "چه خبر", {"moves": [], "reply": "سلامتی"}).text == "سلامتی"


def test_several_moves_are_shown_with_their_price_before_anything_happens():
    town = town_with(BREAKOUT, coins=500)
    shown = several(town, MAMAD, MOTO, LOOK)
    assert all(part in shown.text for part in ("ممد", "موتور", "سروان جدی پشت میز", fa(200), f"{fa(3)} انرژی"))
    assert town.buttons(shown) == [f"all:{job(town.store, player(town)['id'], town.now).id}:1", "card"]
    assert player(town)["coins"] == 500 and not town.rolled


def test_one_button_does_them_all():
    town = town_with(BREAKOUT, coins=500)
    button = town.buttons(several(town, MAMAD, MOTO, LOOK))[0]
    energy = player(town)["energy"]
    tap(town, button)
    card = town.sent[-1].text
    assert "ممد اومد." in card and "موتور رو مفتی جور کردی" in card and "ساعت نه خوابش می‌بره" in card
    assert (player(town)["coins"], player(town)["energy"], len(town.rolled)) == (300, energy - 3, 4)
    assert tap(town, button) == words.REFUSED["old_plan"]


def test_what_cannot_be_done_stops_the_list_and_says_why():
    town = town_with(BREAKOUT, coins=100)
    shown = several(town, LOOK, MAMAD, MOTO)
    assert words.NOT_ALL in shown.text
    tap(town, town.buttons(shown)[0])
    assert "ساعت نه" in town.sent[-1].text and words.REFUSED["no_coins"] in town.sent[-1].text
    assert body.tools(town.store, player(town)["id"]) == [] and player(town)["coins"] == 100


def test_jail_ends_the_list():
    town = town_with(BREAKOUT, coins=500)
    shown = several(town, LOOK, MAMAD)
    town.app.rng = Dice(0, 0)
    tap(town, town.buttons(shown)[0])
    assert words.JAILED in town.sent[-1].text and player(town)["coins"] == 500 and "escape" in last_buttons(town)


def test_a_newer_list_replaces_the_old_button():
    town = town_with(BREAKOUT, coins=500)
    old = town.buttons(several(town, MAMAD, MOTO))[0]
    new = town.buttons(several(town, LOOK, MOTO))[0]
    assert old != new and tap(town, old) == words.REFUSED["old_plan"]
    tap(town, new)
    assert "ساعت نه" in town.sent[-1].text


def test_the_list_works_after_a_restart():
    from test_controller import Town
    town = town_with(BREAKOUT, coins=500)
    button = town.buttons(several(town, MAMAD, MOTO))[0]
    again = Town(store=town.store, start=town.now)
    again.tap(ME, button, chat=ME)
    assert "ممد اومد." in again.sent[-1].text


def test_a_list_is_cleaned():
    read = judge.parse_step([0, 1, 2], TEXT)
    said = read(json.dumps({"allowed": True, "moves": [MAMAD, {"move": "fly"}, MAMAD, LOOK, MOTO, LOOK]}))
    assert [m["move"] for m in (said, *said["more"])] == ["buy", "scout", "get"]  # one of each, three at most
    with pytest.raises(ValueError):
        read(json.dumps({"allowed": True, "moves": [{"move": "fly"}]}))
    gun = {"move": "buy", "thing": {"type": "tool", "name": "اسلحه"}}
    assert read(json.dumps({"allowed": True, "moves": [LOOK, gun]})) == REFUSED


def test_a_skill_that_the_model_calls_a_tool_is_left_out_of_the_list():
    store, me = world_with_job(BREAKOUT)
    wrong = {"move": "get", "thing": {"type": "tool", "name": "قفل‌بازکنی"}, **ENDS}
    assert play(freetext.step, store, me, TEXT, {"moves": [wrong, LOOK]}).move == "scout"
    assert play(freetext.step, store, me, TEXT, {"moves": [wrong]}).status == "unclear"


def test_the_card_says_what_a_helper_was_brought_for():
    town = town_with(BREAKOUT, coins=500)
    answer(town, MAMAD)
    town.dm(ME, "ممد رو می‌برم برای قفل")
    tap(town, next(d for d in last_buttons(town) if d.startswith("buy:")))
    lines = town.sent[-1].text.split("\n")
    lock = next(i for i, line in enumerate(lines) if "قفل بازداشتگاه" in line and "▫️" in line)
    assert "ممد" in lines[lock + 1] and "🎒 همراهته" not in town.sent[-1].text


# ---- a door after a loss

DOOR = {"from": "سرهنگ بی‌خواب", "message": "من با سروان خرده‌حساب دارم.", "secret": "سرهنگ شب‌ها سروان رو می‌فرسته پی نخودسیاه"}


def lost(town, *door):
    town.app.rng = Dice(0, 1, 99)
    tap(town, "go")
    answer(town, {"uses": [], "ideas": [], **ENDS}, *door)
    town.dm(ME, "با سروان گپ می‌زنم")
    return town


def test_somebody_from_the_story_writes_after_a_loss():
    town = lost(town_with(BREAKOUT), DOOR)
    result, message = town.sent[-2:]
    assert "نشد!" in result.text and isinstance(message, Send)
    assert all(part in message.text for part in DOOR.values()) and "card" in town.buttons(message)
    prompt, facts = town.referee.asked[-1]
    assert prompt == judge.DOOR_PROMPT and facts["last_story"] and facts["plan"] == "با سروان گپ می‌زنم"
    mine = job(town.store, player(town)["id"], town.now)
    assert DOOR["secret"] in [thing["name"] for thing in ops.have(town.store, mine).values()]
    assert DOOR["secret"] not in town.store.one("SELECT card FROM scenes WHERE title=?", BREAKOUT)["card"]


def test_the_door_solves_its_obstacle_in_the_next_plan():
    town = lost(town_with(BREAKOUT), DOOR)
    mine = job(town.store, player(town)["id"], town.now)
    assert ops.listed(town.store, mine)[0].startswith("s0.")


def test_two_doors_for_one_job_and_no_more():
    store, me = world_with_job(BREAKOUT)
    mine = job(store, me)
    assert ops.open_door(store, me, mine.id, 0, "راز یک", NOW) and ops.open_door(store, me, mine.id, 1, "راز دو", NOW)
    assert not ops.open_door(store, me, mine.id, 2, "راز سه", NOW)


@pytest.mark.parametrize("change", [lambda s, me: ops.drop(s, me, NOW), lambda s, me: s.run("UPDATE jobs SET id=id+50")])
def test_a_door_that_comes_too_late_changes_nothing(change):
    store, me = world_with_job(BREAKOUT)
    mine = job(store, me)
    change(store, me)
    assert not ops.open_door(store, me, mine.id, 0, "راز", NOW)


def test_a_way_that_is_already_there_is_no_door():
    store, me = world_with_job(BREAKOUT)
    known = next(s["text"] for s in job(store, me).card["obstacles"][0]["solutions"] if s["type"] == "secret")
    assert not ops.open_door(store, me, job(store, me).id, 0, known, NOW)


def test_without_a_model_a_bad_answer_or_a_full_plan_nobody_writes():
    for bad in ({"from": "x"}, DOOR | {"secret": "؟"}, DOOR | {"message": 5}):
        with pytest.raises(ValueError):  # so the next provider is asked
            judge.parse_door(json.dumps({"allowed": True} | bad))
    for door in ((), ({"allowed": False},)):
        town = lost(town_with(BREAKOUT), *door)
        assert "نشد!" in town.sent[-1].text
    town = town_with()
    equip(town, 5)
    town.app.rng = Dice(0, 1, 99)
    asked = len(town.referee.asked)
    tap(town, "went")
    assert len(town.referee.asked) == asked  # every obstacle was solved: there is nothing to open


def test_a_win_opens_no_door():
    town = town_with()
    equip(town, 5)
    tap(town, "went")
    assert town.referee.asked == []
