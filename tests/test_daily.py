"""The plan of the day: one puzzle for the whole city."""

from itertools import permutations

import pytest

from hergomesh import stats
from hergomesh.bot import texts as words
from hergomesh.game import daily, world
from hergomesh.game.cases import CASES
from hergomesh.game.rules import fa
from hergomesh.store import Store
from hergomesh.web.state import picture
from test_controller import GROUP, Town
from test_operations import refused

DAY = 86400
TODAY = daily.FIRST_DAY + 3
NOW = TODAY * DAY + 3600.0
CAT, FOX = 20, 30


def city(*tg_ids):
    store = Store(":memory:")
    return store, *(store.create_player(tg_id, f"Player {tg_id}", NOW)["id"] for tg_id in tg_ids)


def right(day=TODAY):
    """The places in the bag of a plan that solves everything."""
    return daily.solution(daily.case(day))


def wrong(day=TODAY):
    """A thing that opens nothing."""
    case = daily.case(day)
    return next(i for i in range(len(case.kit)) if not any(i in fits for _, fits in case.obstacles))


def solve(store, player_id, day=TODAY, now=NOW):
    for thing in right(day):
        daily.put(store, player_id, day, thing)
    return daily.crack(store, player_id, day, now)


def miss(store, player_id, day=TODAY, now=NOW):
    """A try with everything right but the first obstacle."""
    board = daily.board(store, player_id, day)
    for index, thing in enumerate((wrong(day), *right(day)[1:])):
        if board.draft[index] is None:
            daily.put(store, player_id, day, thing)
    return daily.crack(store, player_id, day, now)


def coins(store, player_id):
    return store.player(player_id)["coins"]


# ---- the puzzles

@pytest.mark.parametrize("raw", CASES, ids=range(len(CASES)))
def test_every_puzzle_can_be_solved_has_a_trap_and_no_forbidden_thing(raw):
    kit = [name.partition(":")[2] for name in raw["kit"]]
    fits = [things for _, things in raw["obstacles"]]
    assert len(kit) == len(set(kit)) == 7 and len(fits) == 4
    assert {thing for things in fits for thing in things} <= set(kit)
    for entry in raw["kit"]:
        world.check_thing(*entry.split(":"))
    ways = [way for way in permutations(kit, 4) if all(a in b for a, b in zip(way, fits))]
    assert ways
    assert any(way[i] != thing for i, things in enumerate(fits) for thing in things
               if not any(w[i] == thing for w in ways) for way in ways)


def test_the_whole_city_gets_the_same_puzzle_and_the_next_day_another_one():
    assert daily.case(TODAY) == daily.case(TODAY) and daily.case(TODAY).title != daily.case(TODAY + 1).title
    assert daily.case(daily.FIRST_DAY).number == 1
    assert len({daily.case(TODAY + i).title for i in range(len(CASES))}) == len(CASES)


def test_the_order_of_the_bag_does_not_give_the_answer_away():
    assert any(list(right(TODAY + i)) != sorted(right(TODAY + i)) for i in range(5))


# ---- by buttons

def test_the_first_try_pays_the_most_and_only_once():
    store, cat = city(CAT)
    before = coins(store, cat)
    end = solve(store, cat)
    assert end.solved and end.over and end.coins == 300 and end.marks == "gggg"
    assert coins(store, cat) == before + 300
    refused("daily_over", daily.put, store, cat, TODAY, 0)
    refused("daily_over", daily.crack, store, cat, TODAY, NOW)
    assert coins(store, cat) == before + 300


def test_a_miss_keeps_what_was_right_and_the_next_try_pays_less():
    store, cat = city(CAT)
    end = miss(store, cat)
    assert (end.solved, end.over, end.coins, end.marks) == (False, False, 0, "rggg")
    board = daily.board(store, cat, TODAY)
    assert board.draft == [None, *right()[1:]] and len(board.tries) == 1
    daily.put(store, cat, TODAY, right()[0])
    assert daily.crack(store, cat, TODAY, NOW).coins == 200


def test_a_thing_that_belongs_to_another_obstacle_is_yellow():
    store, cat = city(CAT)
    a, b, *rest = right()
    case = daily.case(TODAY)
    assert b not in case.obstacles[0][1]
    for thing in (b, wrong(), *rest):
        daily.put(store, cat, TODAY, thing)
    assert daily.crack(store, cat, TODAY, NOW).marks[:2] == "yr"


def test_three_misses_end_the_day_without_coins():
    store, cat = city(CAT)
    before = coins(store, cat)
    ends = [miss(store, cat) for _ in range(3)]
    assert [end.over for end in ends] == [False, False, True] and coins(store, cat) == before
    refused("daily_over", daily.put, store, cat, TODAY, right()[0])


def test_a_double_tap_changes_nothing():
    store, cat = city(CAT)
    daily.put(store, cat, TODAY, right()[0])
    refused("daily_used", daily.put, store, cat, TODAY, right()[0])
    refused("daily_open", daily.crack, store, cat, TODAY, NOW)
    daily.clear(store, cat, TODAY)
    miss(store, cat)
    refused("daily_open", daily.crack, store, cat, TODAY, NOW)  # the second tap does not cost a try
    assert len(daily.board(store, cat, TODAY).tries) == 1


def test_nonsense_from_a_button_is_refused():
    store, cat = city(CAT)
    for thing in (-1, 7, 10**9):
        refused("daily_used", daily.put, store, cat, TODAY, thing)


def test_starting_over_empties_the_plan_but_not_the_tries():
    store, cat = city(CAT)
    miss(store, cat)
    daily.clear(store, cat, TODAY)
    board = daily.board(store, cat, TODAY)
    assert board.draft == [None] * 4 and len(board.tries) == 1


# ---- in the player's own words

def read(uses=(), ideas=(), allowed=True):
    """What the model answers to a written plan."""
    return {"allowed": allowed, "uses": [{"obstacle": o + 1, "with": f"k{t}", "words": w} for o, t, w in uses],
            "ideas": [{"obstacle": o + 1, "words": w} for o, w in ideas], "open": "Dawn.",
            "lines": [{"obstacle": o + 1, "win": f"line {o}", "lose": f"broke {o}"} for o in range(4)],
            "end": "The end.", "noisy": "Noise."}


def town(*tg_ids, now=NOW, **options):
    place = Town(start=now, **options)
    for tg_id in tg_ids:
        place.dm(tg_id, "/start")
        place.store.run("UPDATE openings SET way='run'")
    return place


PLAN = "first alpha then bravo then charlie then delta"
WORDS = ("alpha", "bravo", "charlie", "delta")


def full(things=None):
    return read([(i, thing, WORDS[i]) for i, thing in enumerate(things or right())])


def test_a_written_plan_solves_it_in_one_go_and_tells_a_story():
    place = town(CAT)
    before = place.player(CAT)["coins"]
    place.dm(CAT, "/daily")
    place.referee.answers = [full()]
    place.dm(CAT, PLAN)
    assert place.player(CAT)["coins"] == before + 300
    assert "The end." in place.sent[-1].text and "✍️" in daily.grid(daily.board(place.store, place.player(CAT)["id"], TODAY))


def test_a_convincing_other_use_counts_and_stays_right_for_the_buttons():
    place = town(CAT)
    cat, odd = place.player(CAT)["id"], wrong()
    place.dm(CAT, "/daily")
    place.referee.answers = [read([(0, odd, "alpha")])]
    place.dm(CAT, PLAN)
    board = daily.board(place.store, cat, TODAY)
    assert board.tries[0]["marks"] == "grrr" and board.draft[0] == odd
    for thing in right()[1:]:
        daily.put(place.store, cat, TODAY, thing)
    assert daily.crack(place.store, cat, TODAY, NOW).solved


def test_a_good_idea_is_yellow_and_a_thing_works_once():
    place = town(CAT)
    first = right()[0]
    place.dm(CAT, "/daily")
    place.referee.answers = [read([(0, first, "alpha"), (1, first, "bravo")], [(2, "charlie")])]
    place.dm(CAT, PLAN)
    assert daily.board(place.store, place.player(CAT)["id"], TODAY).tries[0]["marks"] == "gryr"


def test_a_text_about_the_rest_keeps_what_was_right_before():
    place = town(CAT)
    cat = place.player(CAT)["id"]
    miss(place.store, cat)
    place.referee.answers = [read([(0, right()[0], "alpha")])]
    place.dm(CAT, "/daily " + PLAN)
    assert daily.board(place.store, cat, TODAY).solved


def test_a_thing_that_is_moved_does_not_count_twice():
    place = town(CAT)
    cat = place.player(CAT)["id"]
    miss(place.store, cat)
    place.referee.answers = [read([(0, right()[1], "alpha")])]
    place.dm(CAT, "/daily " + PLAN)
    assert daily.board(place.store, cat, TODAY).tries[-1]["marks"] == "grgg"


def test_things_that_are_not_in_the_bag_do_not_count():
    place = town(CAT)
    place.dm(CAT, "/daily")
    place.referee.answers = [read([(0, 99, "alpha")])]
    place.dm(CAT, PLAN)
    assert not daily.board(place.store, place.player(CAT)["id"], TODAY).tries  # nothing in it: no try is lost
    assert words.DAILY_NOTHING in place.sent[-1].text


def test_without_a_model_the_buttons_go_on_and_no_try_is_lost():
    place = town(CAT)
    place.dm(CAT, "/daily")
    place.dm(CAT, PLAN)
    assert words.DAILY_NO_MODEL in place.sent[-1].text
    assert not daily.board(place.store, place.player(CAT)["id"], TODAY).tries
    assert any(b.startswith("pick:") for b in place.buttons(place.sent[-1]))


def test_texts_that_are_no_plan_run_out():
    place = town(CAT)
    for _ in range(daily.IDLE):
        place.referee.answers = [read()]
        place.dm(CAT, "/daily " + PLAN)
    asked = len(place.referee.asked)
    place.dm(CAT, "/daily " + PLAN)
    assert len(place.referee.asked) == asked and words.REFUSED["daily_idle"] in place.sent[-1].text


def test_a_text_that_is_not_allowed_costs_no_try():
    place = town(CAT)
    place.referee.answers = [read(allowed=False)]
    place.dm(CAT, "/daily " + PLAN)
    board = daily.board(place.store, place.player(CAT)["id"], TODAY)
    assert not board.tries and words.DAILY_REJECTED in place.sent[-1].text


def test_a_plan_read_after_midnight_counts_for_its_own_day():
    place = town(CAT, now=(TODAY + 1) * DAY - 5.0)
    place.dm(CAT, "/daily")
    place.referee.answers = [full()]
    place.referee.during = lambda: setattr(place, "now", place.now + 60)
    place.dm(CAT, PLAN)
    assert daily.board(place.store, place.player(CAT)["id"], TODAY).solved


def test_a_try_made_while_the_model_reads_is_not_counted_twice():
    place = town(CAT)
    cat = place.player(CAT)["id"]
    miss(place.store, cat), miss(place.store, cat)
    place.referee.answers = [full()]
    place.referee.during = lambda: miss(place.store, cat)
    before = coins(place.store, cat)
    place.dm(CAT, "/daily " + PLAN)
    assert len(daily.board(place.store, cat, TODAY).tries) == 3 and coins(place.store, cat) == before
    assert words.REFUSED["daily_over"] in place.sent[-1].text


# ---- the screens

def tap_all(place, tg_id, things):
    for thing in things:
        place.tap(tg_id, f"pick:{TODAY}:{thing}", chat=tg_id, message_id=1)


def test_the_puzzle_is_played_with_buttons():
    place = town(CAT)
    place.dm(CAT, words.KEY_DAILY)
    first = place.sent[-1]
    assert daily.case(TODAY).title in first.text
    assert sum(b.startswith("pick:") for b in place.buttons(first)) == 7
    tap_all(place, CAT, right())
    assert f"crack:{TODAY}" in place.buttons(place.sent[-1])
    place.tap(CAT, f"crack:{TODAY}", chat=CAT, message_id=1)
    assert "🟩🟩🟩🟩" in place.sent[-1].text and daily.case(TODAY).win in place.sent[-1].text


def test_the_shared_card_gives_nothing_away_and_leads_here():
    place = town(CAT)
    place.dm(CAT, "/daily")
    tap_all(place, CAT, right())
    place.tap(CAT, f"crack:{TODAY}", chat=CAT, message_id=1)
    links = [b.url for row in place.sent[-1].buttons for b in row if b.url]
    assert len(links) == 1 and links[0].startswith("https://t.me/share/url?")
    board = daily.board(place.store, place.player(CAT)["id"], TODAY)
    card = words.daily_card(board, 1)
    assert board.case.title in card and "🟩" in card and place.player(CAT)["nickname"] not in card
    for name in (*(thing["name"] for thing in board.case.kit), *(name for name, _ in board.case.obstacles)):
        assert name not in card
    assert words.daily_link("testbot").endswith("?start=daily")


def test_yesterdays_button_is_refused():
    place = town(CAT)
    assert place.tap(CAT, f"pick:{TODAY - 1}:0", chat=CAT) == words.REFUSED["daily_old"]
    assert place.tap(CAT, f"crack:{TODAY - 1}", chat=CAT) == words.REFUSED["daily_old"]
    assert place.tap(CAT, f"pick:{TODAY}:0") == words.BAD_BUTTON  # not in a group


def test_a_prisoner_without_energy_can_play():
    place = town(CAT)
    place.store.run("UPDATE players SET energy=0, energy_at=?, jail_until=?", place.now, place.now + 900)
    place.dm(CAT, "/daily")
    tap_all(place, CAT, right())
    place.tap(CAT, f"crack:{TODAY}", chat=CAT, message_id=1)
    assert daily.board(place.store, place.player(CAT)["id"], TODAY).solved


def test_a_text_after_another_button_is_not_a_plan_of_the_day():
    place = town(CAT)
    place.dm(CAT, "/daily")
    place.tap(CAT, "missions", chat=CAT)
    place.dm(CAT, "I want to be the mayor")
    assert not daily.board(place.store, place.player(CAT)["id"], TODAY).idle
    assert "goal" in place.referee.asked[-1][1]


def test_who_is_attacked_answers_that_first():
    from hergomesh.game import fights
    place = town(CAT, FOX)
    place.store.run("UPDATE players SET protected_until=0, dm=1")
    cat, fox = place.player(CAT)["id"], place.player(FOX)["id"]
    place.dm(FOX, "/daily")
    fight_id = fights.begin(place.store, cat, fox, "fight", ("won", "lost"), 1, place.now)
    place.dm(FOX, "I stand behind the door")
    assert fights.get(place.store, fight_id)["way"] == "stand"
    assert not daily.board(place.store, fox, TODAY).idle


def test_a_friends_card_brings_a_new_player_to_the_puzzle_and_then_to_the_story():
    place = Town(start=NOW)
    place.dm(CAT, "/start daily")
    assert daily.case(TODAY).title in place.sent[-1].text and words.OPENING not in place.sent[-1].text
    assert place.player(CAT)["nickname"] in place.sent[0].text
    tap_all(place, CAT, right())
    place.tap(CAT, f"crack:{TODAY}", chat=CAT, message_id=1)
    assert place.sent[-1].text == words.OPENING
    assert stats.report(place.store, place.now)["invited"] == 1
    place.dm(CAT, "/start daily")  # an old player is not counted
    assert stats.report(place.store, place.now)["invited"] == 1


def test_a_win_can_be_shown_in_the_group_once():
    place = town(CAT)
    place.group(CAT, "/here")
    solve(place.store, place.player(CAT)["id"])
    assert place.tap(CAT, f"boast:{TODAY}", chat=CAT) == words.SHARED
    post = place.sent[-1]
    assert post.chat_id == GROUP and "🟩" in post.text and post.buttons[0][0].url.endswith("start=daily")
    assert place.tap(CAT, f"boast:{TODAY}", chat=CAT) == words.REFUSED["already"]
    assert place.sent[-1] is post


def test_a_boast_that_did_not_arrive_can_be_tried_again():
    place = town(CAT)
    place.group(CAT, "/here")
    solve(place.store, place.player(CAT)["id"])
    send, place.app.out = place.app.out, None

    async def lost(message):
        return None
    place.app.out = lost
    assert place.tap(CAT, f"boast:{TODAY}", chat=CAT) == words.SEND_FAILED
    place.app.out = send
    assert place.tap(CAT, f"boast:{TODAY}", chat=CAT) == words.SHARED


def test_there_is_nothing_to_boast_of_before_the_end_or_without_a_group():
    place = town(CAT)
    assert place.tap(CAT, f"boast:{TODAY}", chat=CAT) == words.REFUSED["daily_first"]
    solve(place.store, place.player(CAT)["id"])
    assert place.tap(CAT, f"boast:{TODAY}", chat=CAT) == words.REFUSED["no_group"]


def test_after_three_misses_the_answer_is_told():
    place = town(CAT)
    cat = place.player(CAT)["id"]
    miss(place.store, cat), miss(place.store, cat)
    place.dm(CAT, "/daily")
    place.tap(CAT, f"pick:{TODAY}:{wrong()}", chat=CAT, message_id=1)
    place.tap(CAT, f"crack:{TODAY}", chat=CAT, message_id=1)
    case = daily.case(TODAY)
    assert case.kit[right()[0]]["name"] in place.sent[-1].text and words.DAILY_LOST in place.sent[-1].text


# ---- the city together

def test_the_row_of_days_and_the_place_in_the_city():
    store, cat, fox = city(CAT, FOX)
    for day in (TODAY - 2, TODAY - 1, TODAY):
        solve(store, cat, day, day * DAY + 100)
    solve(store, fox, now=NOW + 5)
    assert daily.streak(store, cat, TODAY) == 3 and daily.streak(store, fox, TODAY) == 1
    assert daily.streak(store, cat, TODAY + 1) == 3  # today is not over yet
    assert daily.streak(store, cat, TODAY + 2) == 0
    assert daily.rank(store, cat, TODAY) == 1 and daily.rank(store, fox, TODAY) == 2
    assert daily.crowd(store, TODAY) == (2, 2)


def test_an_opened_board_without_a_try_does_not_count():
    store, cat = city(CAT)
    daily.put(store, cat, TODAY, 0)
    assert daily.crowd(store, TODAY) == (0, 0)


def test_the_best_neighborhood_has_the_most_solvers():
    store, cat, fox = city(CAT, FOX)
    hood = store.neighborhood_for_chat(GROUP)
    store.run("UPDATE players SET neighborhood_id=? WHERE id=?", hood["id"], cat)
    assert daily.best_hood(store, TODAY) is None
    solve(store, cat)
    miss(store, fox)
    assert daily.best_hood(store, TODAY) == hood["name"]


def test_the_page_knows_the_puzzle_but_not_the_answer():
    place = town(CAT)
    cat = place.player(CAT)["id"]
    place.dm(CAT, "/daily")
    miss(place.store, cat)
    shown = picture(place.app, place.player(CAT))
    assert shown["asked"] == "daily"
    today = shown["daily"]
    assert today["title"] == daily.case(TODAY).title and today["grid"] == ["rggg"]
    assert (today["left"], today["pay"], today["over"], today["share"]) == (2, 200, False, None)
    assert "kit" not in today and "obstacles" not in today
    solve_rest = right()[0]
    daily.put(place.store, cat, TODAY, solve_rest)
    daily.crack(place.store, cat, TODAY, NOW)
    today = picture(place.app, place.player(CAT))["daily"]
    assert today["solved"] and today["share"].startswith("/share/url?") and fa(1) not in today["title"]


def test_the_owner_sees_how_many_solved_it():
    store, cat, fox = city(CAT, FOX)
    solve(store, cat)
    miss(store, fox)
    numbers = stats.report(store, NOW)
    assert numbers["daily"] == (50, 2) and "نقشه‌ی روز" in words.stats(numbers)
