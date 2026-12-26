"""The first minute of a new player, and the three dead ends that made one leave (2026-12-24)."""

import json

import pytest

from fakes import Dice
from hergomesh import judge
from hergomesh.bot import texts as words
from hergomesh.game import body, opening, operations as ops, plans
from hergomesh.game.rules import fa
from hergomesh.referee import REFUSED
from test_controller import Town

ME = 20
STORY = "کیف رو گذاشتی رو سرت و آقای کت‌وشلواری از کنارت رد شد."


def arrived(**options):
    town = Town(**options)
    town.dm(ME, "/start")
    return town


def tap(town, data):
    return town.tap(ME, data, chat=ME)


def me(town):
    return town.player(ME)


def scene_button(town, message):
    return next(d for d in town.buttons(message) if d.startswith("scene:"))


# ---- beginner's luck

def robbed(town):
    town.dm(21, "/start")
    town.store.run("UPDATE players SET protected_until=0")
    town.app.rng = Dice(0, 1, 99)
    tap(town, f"rob:{town.player(21)['id']}")
    town.app.rng = Dice(0, 1, 99)


def test_robbing_a_player_does_not_use_up_beginners_luck():
    town = arrived()
    robbed(town)
    assert words.BEGINNER not in town.sent[-1].text
    town.job(ME, level=5)
    assert words.BEGINNER in town.sent[-1].text


def test_beginners_luck_comes_only_once():
    town = arrived()
    for lucky in (True, False):
        town.app.rng = Dice(0, 1, 99)
        town.job(ME)
        assert (words.BEGINNER in town.sent[-1].text) == lucky


# ---- the chance of a robbery

def test_a_player_sees_the_chance_and_the_loot_before_robbing():
    town = arrived()
    town.dm(21, "/start")
    town.store.run("UPDATE players SET protected_until=0, coins=700")
    tap(town, f"who:{town.player(21)['id']}")
    card = town.sent[-1]
    assert "۴۲٪" in card.text and fa(140) in card.text and any(d.startswith("rob:") for d in town.buttons(card))
    town.store.run("UPDATE players SET protected_until=?", town.now + 60)
    tap(town, f"who:{town.player(21)['id']}")
    assert "٪" not in town.sent[-1].text


# ---- jail

def jailed(town):
    town.store.run("UPDATE players SET jail_until=? WHERE id=?", town.now + 1800, me(town)["id"])


def test_a_prisoner_always_has_something_to_do():
    town = arrived()
    jailed(town)
    tap(town, "cell:train")
    town.app.rng = Dice(0, 1)
    tap(town, "escape")
    assert town.buttons(town.sent[-1]) == ["crewfree", "cell:plan"]  # this message had no button at all
    town.dm(ME, words.KEY_JOBS)
    assert "cell:plan" in town.buttons(town.sent[-1])


def test_a_prisoner_can_take_a_job_and_hear_about_it_but_not_work_on_it():
    town = arrived()
    jailed(town)
    tap(town, "cell:plan")
    tap(town, scene_button(town, town.sent[-1]))
    card = town.sent[-1]
    assert {"cell:talk", "escape"} <= set(town.buttons(card))
    assert words.CELL_CARD in card.text and words.FIRST_CARD not in card.text
    assert tap(town, "scout") == words.REFUSED["jail"] and tap(town, "go") == words.REFUSED["jail"]
    tap(town, "cell:talk")
    assert "card" in town.buttons(town.sent[-1])


def test_who_is_free_or_banned_gets_no_cell():
    town = arrived()
    assert town.app._escape_rows(me(town)["id"]) == ()
    assert tap(town, "cell:plan") == words.REFUSED["free"]
    town.store.run("UPDATE players SET banned=1")
    with pytest.raises(plans.Refused):
        ops.may_start(town.store, me(town)["id"], 1, town.now)


# ---- the first minute

def test_a_new_player_lands_in_the_middle_of_something():
    town = arrived()
    hello, scene = town.sent
    assert hello.keys and scene.text == words.OPENING
    assert town.buttons(scene) == ["open:run", "open:mine", "open:write"]


@pytest.mark.parametrize("way", opening.WAYS)
def test_the_first_job_cannot_fail_and_leads_to_a_real_one(way):
    town = arrived()
    before = me(town)
    tap(town, f"open:{way}")
    end = town.sent[-1]
    assert words.OPENING_ENDS[way] in end.text and town.referee.asked == [] and not town.rolled
    assert me(town)["coins"] == before["coins"] + opening.PAY and me(town)["energy"] == before["energy"]
    tap(town, scene_button(town, end))
    card = town.sent[-1].text
    assert words.FIRST_CARD in card and "✅ دربون" in card and "✅ عمه" not in card
    tap(town, "drop")
    tap(town, f"scene:{town.store.one('SELECT MIN(id) FROM scenes')[0]}")
    assert words.FIRST_CARD not in town.sent[-1].text


def test_a_second_tap_pays_nothing():
    town = arrived()
    tap(town, "open:run")
    coins = me(town)["coins"]
    for data in ("open:run", "open:mine", "open:write"):
        assert tap(town, data) == words.REFUSED["opening_done"]
    assert me(town)["coins"] == coins
    assert tap(town, "open:fly") == words.BAD_BUTTON


def test_an_own_idea_is_told_by_the_model():
    town = arrived()
    tap(town, "open:write")
    town.referee.answers = [{"allowed": True, "story": STORY}]
    town.dm(ME, "کیف رو می‌ذارم رو سرم و خودم رو می‌زنم به خواب")
    # the model may leave it open who has the bag, so the game says it
    assert f"{STORY}\n{words.OPENING_KEPT}" in town.sent[-1].text and scene_button(town, town.sent[-1])
    prompt, facts = town.referee.asked[0]
    assert prompt == judge.OPENING_PROMPT and "کیف" in facts["answer"] and facts["scene"] == words.OPENING
    town.dm(ME, "یه نردبون می‌خوام")  # from now on a text is a goal again
    assert town.referee.asked[-1][0] == judge.GOAL_PROMPT


def test_another_goal_is_not_lost_in_the_story():
    town = arrived()
    scene_id = town.store.one("SELECT id FROM scenes WHERE tier=4 LIMIT 1")[0]
    town.referee.answers = [{"allowed": True, "other": True}, {"allowed": True, "goal": True, "scene": scene_id}]
    town.dm(ME, "می‌خوام بانک بزنم")
    assert [prompt for prompt, _ in town.referee.asked] == [judge.OPENING_PROMPT, judge.GOAL_PROMPT]
    assert ops.current(town.store, me(town)["id"], town.now).scene_id == scene_id
    assert me(town)["coins"] == 500 and words.OPENING_LEFT in [m.text for m in town.sent]
    tap(town, "open:run")  # the bag is still there
    assert me(town)["coins"] == 500 + opening.PAY and town.buttons(town.sent[-1]) == ["jobs"]


def test_without_the_model_an_own_idea_works_too():
    town = arrived()
    town.dm(ME, "کیف رو می‌ذارم رو سرم")
    assert words.OPENING_ENDS["write"] in town.sent[-1].text and me(town)["coins"] == 500 + opening.PAY


def test_a_forbidden_idea_leaves_the_story_open():
    town = arrived()
    town.referee.answers = [{"allowed": False}]
    town.dm(ME, "یه چیز بد")
    assert town.sent[-1].text == words.OPENING_REJECTED and "open:run" in town.buttons(town.sent[-1])
    assert me(town)["coins"] == 500
    tap(town, "open:run")
    assert me(town)["coins"] == 500 + opening.PAY


def test_a_tap_while_the_model_thinks_does_not_pay_twice():
    town = arrived()
    seen = []
    town.referee.during = lambda: seen.append(me(town)["id"] in town.store.busy)
    town.referee.answers = [{"allowed": True, "story": STORY}]
    town.dm(ME, "می‌دوم")
    assert seen == [True] and me(town)["coins"] == 500 + opening.PAY and not town.store.busy
    other = arrived()
    other.store.busy.add(me(other)["id"])
    assert tap(other, "open:run") == words.REFUSED["busy"] and me(other)["coins"] == 500


def test_the_story_waits_through_a_restart_and_a_lost_answer():
    town = arrived()
    again = Town(store=town.store, start=town.now)
    again.dm(ME, "/start")
    assert again.sent[-1].text == words.OPENING
    again.dm(ME, "سلام")
    assert again.sent[-1].text == words.OPENING and again.referee.asked == []
    tap(again, "open:mine")
    again.dm(ME, "/start")  # the end never arrived: the way to the wedding is still there
    wedding = scene_button(again, again.sent[-1])
    again.dm(ME, words.KEY_JOBS)
    assert wedding in again.buttons(again.sent[-1])
    tap(again, wedding)
    tap(again, "drop")
    again.dm(ME, "/start")
    assert again.sent[-1].text == words.welcome(me(again)["nickname"])


def test_who_has_played_before_gets_no_opening():
    town = Town()
    town.app._player(ME)
    town.job(ME)
    town.dm(ME, "/start")
    assert town.sent[-1].text == words.welcome(me(town)["nickname"])
    assert tap(town, "open:run") == words.REFUSED["opening_done"]


def test_a_menu_button_and_a_first_goal_do_not_get_stuck_in_the_story():
    town = arrived()
    town.dm(ME, words.KEY_JOBS)
    assert any(d.startswith("job:") for d in town.buttons(town.sent[-1]))
    tap(town, "write:plan")
    town.dm(ME, "می‌خوام بانک بزنم")
    assert town.referee.asked[-1][0] == judge.GOAL_PROMPT
    fresh = Town()
    fresh.dm(ME, "می‌خوام بانک بزنم")  # wrote before any story was shown
    assert fresh.referee.asked[-1][0] == judge.GOAL_PROMPT


def test_a_hidden_wedding_leaves_the_job_list():
    town = arrived()
    town.store.run("UPDATE scenes SET hidden=1 WHERE title=?", opening.SCENE)
    tap(town, "open:run")
    assert town.buttons(town.sent[-1]) == ["jobs"]


def test_the_answer_for_an_own_idea_is_checked():
    assert judge.parse_opening(json.dumps({"allowed": True, "story": STORY}))["story"] == STORY
    assert judge.parse_opening(json.dumps({"allowed": False})) == REFUSED
    for bad in ({}, {"story": ""}, {"story": 5}, {"story": "؟"}):
        with pytest.raises(ValueError):
            judge.parse_opening(json.dumps({"allowed": True} | bad))


def test_the_suit_opens_the_door_of_the_wedding():
    town = arrived()
    tap(town, "open:run")
    assert opening.TOOL in [tool["name"] for tool in body.tools(town.store, me(town)["id"])]


# ---- what the second tester ran into (2026-12-24)

def at_the_wedding():
    town = arrived()
    tap(town, "open:run")
    tap(town, scene_button(town, town.sent[-1]))
    return town


DOORMAN, AUNT = "دربون تالار که کارت دعوت می‌خواد", "عمه‌خانومی که از همه می‌پرسه تو کی هستی"


def test_a_scout_looks_first_at_what_is_not_solved_yet():
    """The suit solved the doorman, and the only scout that worked brought a secret about him."""
    town = at_the_wedding()
    step = ops.scout(town.store, me(town)["id"], town.now, Dice())
    assert (step.what, step.text) == ("secret", "عمه‌خانوم عاشق تعریف شنیدن از کیفشه")
    found = ops.scout(town.store, me(town)["id"], town.now, Dice())  # nothing is open: the rest
    assert found.text == "عموی داماد رو هیچ‌کس تا حالا ندیده"


def test_a_hint_for_an_open_obstacle_comes_before_a_secret_for_a_solved_one():
    town = at_the_wedding()
    job = ops.current(town.store, me(town)["id"], town.now)
    job.card["obstacles"][1]["solutions"].pop()  # the aunt has no secret, only a skill
    assert ops._to_find(town.store, job)[0] == "hint"


def test_the_card_asks_about_an_obstacle_of_this_job():
    """The tester copied the example of the card, about somebody who is not in this scene."""
    town = at_the_wedding()
    card = town.sent[-1].text
    assert "آبدارچی" not in card and f"«{AUNT}»" in card and f"«{DOORMAN}»" not in card
    ops.scout(town.store, me(town)["id"], town.now, Dice())
    tap(town, "card")
    assert words.ALL_TICKED in town.sent[-1].text and f"«{AUNT}»" not in town.sent[-1].text


def test_the_last_screen_before_the_dice_shows_this_job_and_what_is_there_for_it():
    town = at_the_wedding()
    tap(town, "go")
    ask = town.sent[-1].text
    assert "نردبون" not in ask and f"✅ {DOORMAN}\n     ↳ کت‌وشلوار گرون" in ask
    assert f"▫️ {AUNT}\n     ↳ {words.NOTHING_YET}" in ask and words.CLEVER in ask
    tap(town, "card")
    ops.scout(town.store, me(town)["id"], town.now, Dice())
    tap(town, "go")
    assert words.NOTHING_YET not in town.sent[-1].text and words.CLEVER not in town.sent[-1].text


def test_the_last_screen_does_not_name_a_hidden_obstacle():
    town = arrived()
    scene_id, name = next((row["id"], o["name"]) for row in town.store.all("SELECT id, card FROM scenes")
                          for o in json.loads(row["card"])["obstacles"] if o["hidden"])
    tap(town, f"scene:{scene_id}")
    town.store.run("UPDATE skills SET level=3")
    tap(town, "card")
    assert words.ALL_TICKED not in town.sent[-1].text  # one obstacle is still unseen
    tap(town, "go")
    assert name not in town.sent[-1].text and words.HIDDEN_LEFT in town.sent[-1].text
