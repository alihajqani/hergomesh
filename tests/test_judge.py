import json

import pytest

from hergomesh import judge
from hergomesh.game import world
from hergomesh.referee import REFUSED
from hergomesh.store import Store

ENDS = {"success_text": "شد!", "fail_text": "نشد!"}


def read(parse, **answer):
    return parse(json.dumps({"allowed": True} | answer))


def test_a_refused_text_is_refused_by_every_parser():
    for parse in (judge.parse_goal(None, []), judge.parse_step([0]), judge.parse_final(""), judge.parse_chase):
        assert parse('{"allowed": false}') == REFUSED
        with pytest.raises(ValueError):
            parse('{"allowed": "yes"}')


def test_a_goal_names_a_scene_that_was_offered():
    parse = judge.parse_goal(None, [3, 4])
    assert read(parse, goal=True, scene=3) == {"allowed": True, "scene": 3}
    with pytest.raises(ValueError):
        read(parse, goal=True, scene=5)


def test_a_text_without_a_goal_gets_a_short_answer():
    parse = judge.parse_goal(None, [])
    assert read(parse, goal=False, reply="سلام به روی ماهت") == {"allowed": True, "reply": "سلام به روی ماهت"}


def test_a_draft_becomes_a_card():
    store = Store(":memory:")
    world.seed(store)
    obstacle = {"name": "در", "solutions": [{"type": "skill", "name": "زور", "level": 2},
                                            {"type": "secret", "text": "در بازه"}]}
    draft = {"title": "یه کار", "line": "یه جا", "tier": 1, "kind": "other", "obstacles": [obstacle] * 2}
    assert read(judge.parse_goal(store, []), goal=True, scene=None, draft=draft)["card"]["title"] == "یه کار"


def test_a_step_is_read_with_its_thing():
    parse = judge.parse_step([0, 2])
    step = read(parse, move="buy", obstacle=3, thing={"type": "tool", "name": "موتور", "cost": 3}, **ENDS)
    assert (step["move"], step["obstacle"], step["thing"]["name"], step["success_text"]) == ("buy", 2, "موتور", "شد!")
    assert read(parse, move="scout", obstacle=2)["obstacle"] is None  # not known to the player
    assert read(parse, move="scout", obstacle="x")["fail_text"] == ""


@pytest.mark.parametrize("answer", [
    {"move": "fly"}, {"move": "buy"}, {"move": "buy", "thing": {"type": "skill", "name": "زور"}},
    {"move": "train", "thing": {"type": "tool", "name": "موتور"}}, {"move": "get", "thing": "موتور"}])
def test_a_step_that_makes_no_sense_is_a_bad_answer(answer):
    with pytest.raises(ValueError):
        read(judge.parse_step([0]), **answer)


def test_a_weapon_is_refused_not_retried():
    weapon = {"type": "tool", "name": "اسلحه‌ی کمری"}
    assert read(judge.parse_step([0]), move="buy", thing=weapon) == REFUSED


def test_a_final_plan_counts_obstacles_from_one():
    parse = judge.parse_final("اول این بعد اون")
    final = read(parse, uses=[{"obstacle": 1, "with": "t5", "words": "اول این"},
                              {"obstacle": 2, "with": "s1.0", "words": "بعد اون"}, "x", {"obstacle": "1"},
                              {"obstacle": True, "with": "t1", "words": "این"}],
                 ideas=[{"obstacle": 3, "words": "بعد اون"}, {"obstacle": 2, "words": "این تو نقشه نیست"}, 1], **ENDS)
    assert final["uses"] == [(0, "t5"), (1, "s1.0")] and final["ideas"] == [2]
    assert read(parse, uses=None, ideas=None, **ENDS)["ideas"] == []
    with pytest.raises(ValueError):
        read(parse, uses=[])


def used(plan, *uses):
    uses = [{"obstacle": number, "with": ref, "words": words} for number, ref, words in uses]
    return read(judge.parse_final(plan), uses=uses, **ENDS)["uses"]


def test_a_use_must_quote_the_plan():
    plan = "می‌پرم رو قطار، با «دریل» درو باز می‌کنم"
    assert used(plan, (1, "t1", "می پرم رو قطار"), (2, "t2", "با دریل"), (3, "t3", "مأمور چرت می‌زنه"),
                (4, "t4", ""), (4, "t5", None), (4, "t6", "رو")) == [(0, "t1"), (1, "t2")]


def test_the_same_words_do_not_solve_two_obstacles():
    assert used("برج رو بخر ازم", (1, "t1", "برج رو بخر"), (1, "t2", "برج رو بخر"), (2, "t3", "برج رو بخر"),
                (3, "t4", "برج رو بخر ازم"), (2, "t5", "رو بخر")) == [(0, "t1"), (0, "t2")]


def test_a_chase_needs_both_endings():
    assert read(judge.parse_chase, idea=True, **ENDS) == {"allowed": True, "idea": True, **ENDS}
    assert read(judge.parse_chase, idea="yes", **ENDS)["idea"] is False
    with pytest.raises(ValueError):
        read(judge.parse_chase, idea=True)


def test_every_prompt_asks_for_one_voice():
    from hergomesh import referee
    for prompt in (judge.GOAL_PROMPT, judge.STEP_PROMPT, judge.FINAL_PROMPT, judge.CHASE_PROMPT,
                   referee.JUDGE_PROMPT, referee.NARRATOR_PROMPT):
        assert judge.VOICE in prompt


def test_a_step_that_is_a_whole_plan_says_so():
    parse = judge.parse_step([0])
    assert read(parse, move="none", plan=True)["plan"] is True
    assert read(parse, move="none")["plan"] is False and read(parse, move="none", plan="yes")["plan"] is False
    assert read(parse, move="scout", plan=True)["plan"] is False
