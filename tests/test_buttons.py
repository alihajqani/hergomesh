"""Playing without typing a command."""

import asyncio

import pytest

from fakes import Dice, FakeReferee
from hergomesh.bot import texts as words
from hergomesh.bot.controller import Edit, Send
from hergomesh.game.rules import fa
from test_controller import GROUP, Town, texts


def keys(message):
    return [key for row in message.keys for key in row]


def test_private_chat_has_menu_keys_that_work_like_commands():
    town = Town()
    town.dm(20, "/start")
    assert keys(town.sent[0]) == [words.KEY_JOBS, words.KEY_DAILY, words.KEY_PEOPLE, words.KEY_MISSIONS,
                                  words.KEY_ME, words.KEY_TOP, words.KEY_HELP]
    town.dm(20, words.KEY_ME)
    assert town.player(20)["nickname"] in town.sent[-1].text
    town.dm(20, words.KEY_TOP)
    assert fa(500) in town.sent[-1].text


def test_a_message_that_is_edited_later_never_carries_the_keys():
    """Telegram refuses to edit a message that came with a reply keyboard."""
    town = Town()
    town.dm(20, "/plan I rob the bank")
    edited = {m.message_id for m in town.sent if isinstance(m, Edit)}
    assert edited and all(not town.sent[i - 1].keys for i in edited)


def jobs(town, tg_id=20):
    town.dm(tg_id, words.KEY_JOBS)
    return [d for d in town.buttons(town.sent[-1]) if d.startswith("job:")]


def test_a_ready_job_is_played_with_the_odds_it_shows():
    town = Town()
    offers = jobs(town)
    assert [offer.split(":")[1] for offer in offers] == ["1", "3", "5"]
    town.referee.verdict.difficulty = 1  # the model thinks it is easy, but the job says otherwise
    town.tap(20, offers[1], chat=20)
    assert town.player(20)["coins"] == 650 and town.player(20)["energy"] == 8
    assert town.referee.plans[0][0] in words.JOBS[3]


def test_a_ready_job_is_never_rejected():
    town = Town()
    town.referee.verdict.allowed = False
    town.tap(20, jobs(town)[0], chat=20)
    assert town.player(20)["coins"] == 550


@pytest.mark.parametrize("data", ["job:2:0", "job:1:999", "job:1:-1", "job:9:0"])
def test_a_job_that_does_not_exist_is_a_bad_button(data):
    town = Town()
    assert words.BAD_BUTTON in town.tap(20, data, chat=20)
    assert town.referee.plans == []


def test_own_plan_is_read_as_a_goal():
    town = Town()
    town.tap(20, "write:plan", chat=20)
    assert town.sent[-1].text == words.ASK["plan"]
    town.dm(20, "I rob the bank")
    assert town.referee.asked[0][1]["goal"] == "I rob the bank"


def test_a_menu_key_cancels_the_question():
    town = Town()
    town.tap(20, "write:nick", chat=20)
    town.dm(20, words.KEY_ME)
    town.dm(20, "Night Fox")
    assert town.player(20)["nickname"] != "Night Fox"


def test_new_name_by_button_asks_again_after_a_bad_one():
    town = Town()
    town.tap(20, "write:nick", chat=20)
    town.dm(20, "x")
    assert town.sent[-1].text == words.NICK_BAD
    town.dm(20, "Night Fox")
    assert town.player(20)["nickname"] == "Night Fox"


def two_people(town):
    town.dm(20, "/start")
    town.dm(21, "/start")
    town.now += 2 * 86400  # no longer safe
    return town.player(20), town.player(21)


def test_people_can_be_robbed_by_buttons():
    town = Town()
    _, victim = two_people(town)
    town.now -= 2 * 86400
    town.tap(20, f"who:{victim['id']}", chat=20)
    assert f"rob:{victim['id']}" not in town.buttons(town.sent[-1])  # still safe
    town.now += 2 * 86400
    town.dm(20, words.KEY_PEOPLE)
    assert town.buttons(town.sent[-1]) == [f"who:{victim['id']}"]
    town.tap(20, f"who:{victim['id']}", chat=20)
    assert f"rob:{victim['id']}" in town.buttons(town.sent[-1])
    town.tap(20, f"rob:{victim['id']}", chat=20)
    assert (town.player(20)["coins"], town.player(21)["coins"]) == (600, 400)


def test_bounty_and_bail_by_buttons():
    town = Town()
    _, friend = two_people(town)
    town.tap(20, f"who:{friend['id']}", chat=20)
    assert f"bail:{friend['id']}" not in town.buttons(town.sent[-1])
    town.store.run("UPDATE players SET jail_until=? WHERE id=?", town.now + 900, friend["id"])
    town.tap(20, f"who:{friend['id']}", chat=20)
    assert f"bail:{friend['id']}" in town.buttons(town.sent[-1])
    assert friend["nickname"] in town.tap(20, f"bail:{friend['id']}", chat=20)
    assert town.player(21)["jail_until"] <= town.now
    assert friend["nickname"] in town.tap(20, f"bounty:{friend['id']}:100", chat=20)
    assert town.store.one("SELECT amount FROM bounties")[0] == 90


def test_private_buttons_do_nothing_in_a_group():
    """The answer would show the player's secrets to everyone."""
    town = Town()
    for data in ("job:1:0", "write:plan", "rob:1", "who:1", "jobs"):
        assert words.BAD_BUTTON in town.tap(20, data)
    assert town.sent == []


def test_group_menu_starts_a_heist_and_says_how_long_to_wait():
    town = Town()
    town.run(town.app.bot_added(GROUP))
    assert {"heist", "top", "here"} <= set(town.buttons(town.sent[-1]))
    town.tap(11, "heist")
    assert any(d.startswith("join:") for d in town.buttons(town.sent[-1]))
    count = len(town.sent)
    assert words.HEIST_IS_OPEN in town.tap(11, "heist")
    town.tick(180)  # nobody came
    assert words.HEIST_WAIT.format(fa(2)) in town.tap(11, "heist")
    town.now += 120
    town.tap(11, "heist")
    assert any(d.startswith("join:") for d in town.buttons(town.sent[-1])) and len(town.sent) > count


def test_group_best_players_by_button_do_not_flood():
    town = Town()
    town.tap(11, "top")
    town.tap(12, "top")
    assert len(town.sent) == 1


def test_here_by_button():
    town = Town()
    assert words.HERE_SET in town.tap(11, "here")


# ---- the dice

def result(*numbers, difficulty=3):
    """The messages of a second job: the first one cannot fail."""
    town = Town()
    town.job(20)
    before = len(town.sent)
    town.app.rng = Dice(*numbers)
    town.job(20, difficulty)
    return town, town.sent[before:]


def test_the_number_to_beat_is_shown_above_the_dice_and_the_result_below():
    town, (waiting, rolling, final) = result(2, 2, 99, difficulty=3)  # 45%: eight or more
    assert isinstance(waiting, Send) and isinstance(rolling, Edit) and isinstance(final, Send)
    assert fa(8) in rolling.text and "It failed" not in rolling.text
    assert town.rolled[-2:] == [(20, len(town.sent) - 1)] * 2  # the dice fall just before the result
    assert words.sum_line((3, 3)) in final.text and "It failed!" in final.text
    assert words.MISSED_BY.format(fa(2)) in final.text and "jobs" in town.buttons(final)


def test_a_double_six_and_a_double_one_are_special():
    _, (*_, final) = result(5, 5)
    assert words.LEGEND in final.text
    _, (*_, final) = result(0, 0)
    assert words.DISASTER in final.text


def test_beginners_luck_is_named():
    town = Town()
    town.app.rng = Dice(0, 1)
    town.job(20)
    assert words.BEGINNER in town.sent[-1].text


def test_the_heist_shows_its_dice():
    town = Town()
    event = town.heist()
    for tg_id, role in ((11, "driver"), (12, "hacker"), (13, "lookout")):
        town.tap(tg_id, f"join:{event}:{role}")
    town.tick(180)
    messages = town.tick(60)
    assert words.heist_rolling(town.store.event_data(event)["target"], 8) == messages[0].text  # 45%
    assert town.rolled[-2:] == [(GROUP, len(town.sent) - len(messages) + 1)] * 2  # in the group
    assert words.sum_line((4, 5)) in messages[1].text and fa(8) in messages[1].text


def test_two_ticks_while_the_heist_dice_roll_decide_it_once():
    town = Town()
    event = town.heist()
    for tg_id in (11, 12, 13):
        town.tap(tg_id, f"join:{event}:driver")
    town.tick(180)
    town.now += 60
    rolled = len(town.rolled)

    async def dice_still_rolling(seconds):
        await asyncio.sleep(0.01)
    town.app.pause = dice_still_rolling

    async def twice():
        await asyncio.gather(town.app.tick(), town.app.tick())
    town.run(twice())
    assert len(town.rolled) - rolled == 2
    assert town.store.one("SELECT COUNT(*) FROM actions WHERE kind='heist'")[0] == 1


# ---- escape from jail

def prisoner(**options):
    town = Town(**options)
    town.dm(20, "/start")
    town.store.run("UPDATE players SET jail_until=? WHERE tg_id=20", town.now + 900)
    return town


@pytest.mark.parametrize("text", [words.KEY_JOBS, words.KEY_ME, "/plan I rob the bank"])
def test_a_prisoner_is_offered_the_escape_once(text):
    town = prisoner()
    town.dm(20, text)
    assert "escape" in town.buttons(town.sent[-1])
    town.app.rng = Dice(1)
    town.tap(20, "escape", chat=20)
    town.dm(20, text)
    assert "escape" not in town.buttons(town.sent[-1])
    assert town.tap(20, "escape", chat=20) == words.REFUSED["escape_used"]


def test_an_escape_shows_the_number_first_and_then_the_result():
    town = prisoner()
    before = len(town.sent)
    town.tap(20, "escape", chat=20)
    start, end = town.sent[before:]
    assert isinstance(start, Send) and isinstance(end, Send) and not start.keys
    assert fa(8) in start.text and words.sum_line((4, 5)) not in start.text
    assert town.rolled == [(20, before + 1)] * 2
    assert words.sum_line((4, 5)) in end.text and "jobs" in town.buttons(end)
    assert town.player(20)["jail_until"] <= town.now


def test_a_plan_that_ends_in_jail_offers_the_escape():
    town, (*_, final) = result(0, 0)
    assert "escape" in town.buttons(final)
    town, (*_, final) = result(2, 2, 99)  # it failed, without jail
    assert "escape" not in town.buttons(final)


def test_a_failed_heist_offers_the_escape_in_the_group_and_answers_privately():
    town = Town()
    event = town.heist()
    for tg_id in (11, 12, 13):
        town.tap(tg_id, f"join:{event}:driver")
    town.tick(180)
    town.app.rng = Dice(0, 1, 0, 99, 99)  # only the first one is caught
    town.referee.story = "A sad story."
    for message in town.tick(60)[-2:]:  # the result, and the same message with the story
        assert "escape" in town.buttons(message)
    count = len(town.sent)
    assert words.sum_line((4, 5)) in town.tap(11, "escape")  # no dice in the group, only the popup
    assert town.tap(12, "escape") == words.REFUSED["free"]
    assert len(town.sent) == count and town.player(11)["jail_until"] <= town.now


def test_a_heist_that_never_reached_the_group_does_not_block_the_next_one():
    town = Town()
    working = town.app.out

    async def broken(message):
        return None

    town.app.out = broken
    assert town.tap(11, "heist").startswith(words.SEND_FAILED)
    town.app.out = working
    assert town.store.one("SELECT 1 FROM events") is None
    assert town.tick(3) == []  # the clock waits a minute, so there is no storm of tries
    assert town.tap(11, "heist") == words.HEIST_STARTED


def test_the_clock_tries_an_unseen_heist_again_after_a_minute():
    town = Town()
    working = town.app.out

    async def broken(message):
        return None

    town.tap(11, "top")
    town.app.out = broken
    town.tick()
    town.app.out = working
    town.tap(11, "top")
    assert town.tick(30) == []
    assert any(d.startswith("join:") for m in town.tick(30) for d in town.buttons(m))
