import pytest

from fakes import Dice
from hergomesh.game import body, operations as ops, world
from hergomesh.game.errors import Refused
from hergomesh.store import Store

NOW = 1_000_000.0
DAY = 86400
BANK = "سرقت از بانک مرکزی محله"
ENDS = ("It worked!", "It failed!")


def scene_id(store, title=BANK):
    return store.one("SELECT id FROM scenes WHERE title=?", title)["id"]


def ref(store, name):
    return f"t{store.one('SELECT id FROM things WHERE name=?', name)['id']}"


def give(store, me, *names):
    for name in names:
        body.give_tool(store, me, int(ref(store, name)[1:]))


def world_with_job(title=BANK):
    store = Store(":memory:")
    world.seed(store)
    me = store.create_player(1, "Cat", now=0)["id"]
    body.ensure(store, me, Dice())  # strength 2, breath 1
    store.run("UPDATE players SET coins=5000 WHERE id=?", me)
    ops.start(store, me, scene_id(store, title), NOW)
    return store, me


def refused(code, call, *args, **kwargs):
    with pytest.raises(Refused) as error:
        call(*args, **kwargs)
    assert error.value.code == code


def job(store, me, now=NOW):
    return ops.current(store, me, now)


def go(store, me, claims, idea=None, dice=None, now=NOW):
    return ops.go(store, me, claims, idea, ENDS, 1, now, dice or Dice())


TOOLS = ("لباس نگهبان", "سوسک پلاستیکی", "اسپری رنگ", "موتور")


def ready(store, me, count=5):
    """The player owns a solution for this many obstacles; returns the claims. The fifth is
    strength 3, for the heavy bags."""
    give(store, me, *TOOLS[:count])
    claims = {i: ref(store, name) for i, name in enumerate(TOOLS[:count])}
    if count > len(TOOLS):
        store.run("UPDATE skills SET level=3 WHERE player_id=? AND thing_id=?", me, int(ref(store, "زور")[1:]))
        claims[len(TOOLS)] = ref(store, "زور")
    return claims


# ---- the chance

def test_the_chance_grows_with_each_solved_obstacle():
    assert [ops.chance(2 * solved, 4) for solved in range(5)] == [5, 25, 45, 65, 85]
    assert [ops.chance(2 * solved, 3) for solved in range(4)] == [5, 30, 55, 85]
    assert [ops.chance(halves, 5) for halves in (1, 10)] == [10, 85]


# ---- starting and stopping

def test_opening_a_job_is_free_and_only_one_is_open():
    store, me = world_with_job()
    assert store.player(me)["energy"] == 10
    refused("job_open", ops.start, store, me, scene_id(store), NOW)
    ops.drop(store, me, NOW)
    assert job(store, me) is None
    refused("no_job", ops.drop, store, me, NOW)


def test_a_job_ends_after_a_week():
    store, me = world_with_job()
    assert job(store, me, NOW + 7 * DAY - 1)
    assert job(store, me, NOW + 7 * DAY) is None
    ops.start(store, me, scene_id(store), NOW + 7 * DAY)


def test_a_hidden_or_unknown_scene_cannot_be_started():
    store, me = world_with_job()
    ops.drop(store, me, NOW)
    refused("unknown_scene", ops.start, store, me, 999, NOW)
    world.hide_scene(store, scene_id(store))
    refused("unknown_scene", ops.start, store, me, scene_id(store), NOW)


def test_a_job_keeps_its_own_copy_of_the_scene():
    store, me = world_with_job()
    store.run("UPDATE scenes SET card='{}'")
    assert job(store, me).card["title"] == BANK


# ---- preparing

def test_scouting_finds_a_hidden_obstacle_then_secrets_then_hints():
    store, me = world_with_job()
    store.run("UPDATE players SET energy_at=? WHERE id=?", NOW, me)
    assert job(store, me).seen == [0, 1, 3, 4]
    first = ops.scout(store, me, NOW, Dice())
    assert (first.ok, first.what, first.text) == (True, "obstacle", "دوربین راهرو")
    second = ops.scout(store, me, NOW, Dice())
    assert second.what == "secret" and "ساعت دو" in second.text
    assert "s0.0" in ops.have(store, job(store, me))
    assert ops.scout(store, me, NOW, Dice()).what == "secret"
    third = ops.scout(store, me, NOW, Dice())
    # the secrets solved the guard and the key, so the first open obstacle is the camera
    assert third.what == "hint" and third.text == ("اسپری رنگ", "دوربین راهرو")
    assert store.player(me)["energy"] == 6


def test_scouting_can_look_at_one_obstacle():
    store, me = world_with_job()
    step = ops.scout(store, me, NOW, Dice(), obstacle=1)
    assert step.what == "secret" and "سوسک" in step.text


def test_failed_scouting_finds_nothing_and_a_double_one_means_jail():
    store, me = world_with_job()
    step = ops.scout(store, me, NOW, Dice(1, 2))  # shows 5, needs 6
    assert (step.ok, step.need, step.roll, step.jailed) == (False, 6, (2, 3), False)
    assert ops.scout(store, me, NOW, Dice(0, 0)).jailed
    refused("jail", ops.scout, store, me, NOW, Dice())
    assert job(store, me).seen == [0, 1, 3, 4] and job(store, me).found == []


def test_scouting_with_nothing_left_is_free():
    store, me = world_with_job()
    for _ in range(40):
        store.run("UPDATE players SET energy=10 WHERE id=?", me)
        try:
            ops.scout(store, me, NOW, Dice())
        except Refused as end:
            assert end.code == "nothing_left"
            break
    assert store.player(me)["energy"] == 10
    assert len(job(store, me).seen) == 5 and len(job(store, me).found) == 2


def test_buying_costs_the_price_and_one_energy():
    store, me = world_with_job()
    moto = int(ref(store, "موتور")[1:])
    ops.buy(store, me, moto, NOW)
    assert (store.player(me)["coins"], store.player(me)["energy"]) == (4800, 9)
    refused("have_it", ops.buy, store, me, moto, NOW)
    assert ref(store, "موتور") in ops.have(store, job(store, me))


def test_a_helper_works_for_one_job():
    store, me = world_with_job()
    ops.buy(store, me, int(ref(store, "آبدارچی")[1:]), NOW)
    assert ref(store, "آبدارچی") in ops.have(store, job(store, me))
    ops.drop(store, me, NOW)
    ops.start(store, me, scene_id(store), NOW)
    assert ref(store, "آبدارچی") not in ops.have(store, job(store, me))


def test_what_cannot_be_bought_or_paid():
    store, me = world_with_job()
    refused("unknown_thing", ops.buy, store, me, int(ref(store, "زور")[1:]), NOW)
    refused("unknown_thing", ops.buy, store, me, 9999, NOW)
    store.run("UPDATE players SET coins=10 WHERE id=?", me)
    refused("no_coins", ops.buy, store, me, int(ref(store, "موتور")[1:]), NOW)
    assert store.player(me)["energy"] == 10


def test_getting_a_tool_for_free_is_a_coin_flip():
    store, me = world_with_job()
    moto = int(ref(store, "موتور")[1:])
    step = ops.grab(store, me, moto, NOW, Dice(2, 2))
    assert (step.ok, step.need) == (False, 7)
    assert ops.grab(store, me, moto, NOW, Dice(3, 2)).ok
    assert store.player(me)["coins"] == 5000
    refused("unknown_thing", ops.grab, store, me, int(ref(store, "آبدارچی")[1:]), NOW, Dice())


def test_the_shop_mixes_useful_things_with_others_and_stays_the_same():
    store, me = world_with_job()
    names = [row["name"] for row in ops.shelf(store, job(store, me))]
    assert {"موتور", "لباس نگهبان", "سوسک پلاستیکی"} <= set(names)
    assert "اسپری رنگ" not in names  # it would give the hidden camera away
    listed = {"موتور", "لباس نگهبان", "سوسک پلاستیکی", "نگهبان شیفت شب", "راننده‌ی پایه"}
    assert len(set(names) - listed) == ops.DECOYS
    assert names == [row["name"] for row in ops.shelf(store, job(store, me))]


# ---- going

def test_a_perfect_plan_pays_at_once():
    store, me = world_with_job()
    result = go(store, me, ready(store, me))
    assert (result.chance, result.need, result.success, result.chase) == (83, 5, True, False)
    assert result.delta == 1000 and store.player(me)["coins"] == 6000
    assert [mark.state for mark in result.marks] == ["solved"] * 5
    assert job(store, me) is None
    assert [row["name"] for row in body.tools(store, me)] == ["موتور"]  # the strong one is left
    assert store.player(me)["energy"] == 8
    story = store.one("SELECT * FROM actions WHERE id=?", result.action_id)
    assert (story["kind"], story["success"], story["delta"]) == ("theft", 1, 1000)


def test_claiming_a_thing_you_do_not_have_solves_nothing():
    store, me = world_with_job()
    result = go(store, me, {0: ref(store, "موتور"), 1: "s1.0", 2: "t9999", 3: "junk", 9: "t1"})
    assert result.chance == 3 and {mark.state for mark in result.marks} == {"open"}  # only a double six


def test_a_skill_below_the_level_is_too_weak():
    store, me = world_with_job()
    result = go(store, me, {3: ref(store, "نفس")})  # breath 1, needs 3
    assert [mark.state for mark in result.marks] == ["open", "open", "open", "weak", "open"]
    assert result.chance == 3


def test_an_unlisted_thing_can_solve_one_obstacle_but_not_all():
    store, me = world_with_job()
    give(store, me, "آینه‌ی جیبی")
    mirror = ref(store, "آینه‌ی جیبی")
    result = go(store, me, {0: mirror, 1: mirror, 2: mirror, 3: mirror})
    assert [mark.state for mark in result.marks] == ["solved", "open", "open", "open", "open"]


def test_an_unlisted_skill_must_be_good():
    store, me = world_with_job()
    marks = go(store, me, {0: ref(store, "زور"), 1: ref(store, "نفس")}).marks  # levels 2 and 1
    assert [mark.state for mark in marks[:2]] == ["solved", "weak"]


def test_an_idea_counts_half():
    store, me = world_with_job()
    result = go(store, me, {}, idea=0)
    assert (result.marks[0].state, result.chance) == ("idea", 8)  # 10%, so eleven or more


def test_an_idea_for_a_solved_obstacle_adds_nothing():
    store, me = world_with_job()
    assert go(store, me, ready(store, me, 1), idea=0).chance == 17  # 20%, so ten or more


def test_a_lost_operation_takes_the_tools_and_keeps_the_job():
    store, me = world_with_job()
    result = go(store, me, ready(store, me), dice=Dice(0, 1, 99))  # shows 3, needs 5, no jail
    assert (result.success, result.penalty, result.story) == (False, None, "It failed!")
    assert body.tools(store, me) == [] and store.player(me)["coins"] == 5000
    assert job(store, me).seen == [0, 1, 2, 3, 4]  # now the camera is known


def test_a_lost_operation_can_mean_jail():
    store, me = world_with_job()
    assert go(store, me, {}, dice=Dice(2, 2, 39)).penalty == "jail"
    assert store.player(me)["jail_until"] == NOW + 1800


def test_a_double_one_is_always_jail():
    store, me = world_with_job()
    assert go(store, me, ready(store, me), dice=Dice(0, 0, 99)).penalty == "jail"


def test_a_double_six_doubles_only_a_prepared_plan():
    store, me = world_with_job()
    prepared = go(store, me, ready(store, me), dice=Dice(5, 5))
    assert (prepared.delta, prepared.doubled) == (2000, True)
    store, me = world_with_job()
    lucky = go(store, me, ready(store, me, 1), dice=Dice(5, 5))
    assert lucky.success and (lucky.reward, lucky.doubled) == (1000, False)


def test_the_same_scene_pays_once_a_week():
    store, me = world_with_job()
    go(store, me, ready(store, me))
    refused("won_recently", ops.start, store, me, scene_id(store), NOW + 7 * DAY - 1)
    ops.start(store, me, scene_id(store), NOW + 7 * DAY)


def test_going_needs_two_energy():
    store, me = world_with_job()
    store.run("UPDATE players SET energy=1, energy_at=? WHERE id=?", NOW, me)
    refused("no_energy", go, store, me, {})


def test_by_hand_the_best_listed_solutions_are_used():
    store, me = world_with_job()
    ready(store, me, 2)
    ops.scout(store, me, NOW, Dice(), obstacle=0)
    assert ops.listed(store, job(store, me)) == {0: "s0.0", 1: ref(store, "سوسک پلاستیکی")}


# ---- the chase

def chased(count=3):
    store, me = world_with_job()
    result = go(store, me, ready(store, me, count))
    assert result.success and result.chase and result.delta == 0
    return store, me, job(store, me)


def test_a_win_with_an_open_obstacle_starts_a_chase_of_ten_minutes():
    store, me, running = chased()
    assert (running.state, running.ends_at) == ("chase", NOW + 600)
    assert store.player(me)["coins"] == 5000
    refused("in_chase", go, store, me, {})
    refused("in_chase", ops.drop, store, me, NOW)
    refused("in_chase", ops.scout, store, me, NOW, Dice())


def test_getting_away_pays_everything_once():
    store, me, running = chased()
    end = ops.flee(store, running.id, False, ("Away!", "Caught!"), 1, NOW + 5, Dice())
    assert (end.chance, end.caught, end.delta) == (42, False, 1000)  # 35, and breath 1: eight or more
    assert store.player(me)["coins"] == 6000
    assert "It worked!" in end.story and "Away!" in end.story
    refused("no_job", ops.flee, store, running.id, False, ENDS, 1, NOW + 6, Dice())
    assert store.player(me)["coins"] == 6000


def test_being_caught_costs_half_and_jail():
    store, me, running = chased()
    end = ops.flee(store, running.id, False, ("Away!", "Caught!"), 1, NOW + 5, Dice(0, 0))
    assert (end.caught, end.delta, end.penalty) == (True, 500, "jail")
    assert store.player(me)["jail_until"] == NOW + 5 + 1800


def test_a_prepared_way_out_and_a_good_idea_help():
    store, me = world_with_job()
    give(store, me, "موتور")
    go(store, me, {3: ref(store, "موتور")}, dice=Dice(5, 4))  # 20% needs ten or more
    end = ops.flee(store, job(store, me).id, True, ENDS, 1, NOW, Dice())
    assert end.chance == 72  # 35 + 10 + 20 + 10, so six or more


def test_the_escape_chance_has_a_top():
    store, me, running = chased()
    store.run("UPDATE skills SET level=5 WHERE player_id=?", me)
    assert ops.flee(store, running.id, True, ENDS, 1, NOW, Dice()).chance == 83  # 85%: five or more


def test_overdue_chases_are_found():
    store, me, running = chased()
    assert ops.overdue(store, NOW + 599) == []
    assert [row["id"] for row in ops.overdue(store, NOW + 600)] == [running.id]


def test_only_training_solves_a_training_obstacle():
    store, me = world_with_job()
    give(store, me, "طناب و قلاب")
    strength, bags = ref(store, "زور"), len(job(store, me).card["obstacles"]) - 1
    marks = go(store, me, {bags: ref(store, "طناب و قلاب")}, idea=bags).marks
    assert marks[bags].state == "open"
    store, me = world_with_job()
    assert go(store, me, {bags: strength}).marks[bags].state == "weak"  # strength 2, it needs 3


def test_a_job_lasts_a_week_after_the_last_step():
    store, me = world_with_job()
    ops.scout(store, me, NOW + 5 * DAY, Dice())
    assert job(store, me, NOW + 11 * DAY) is not None
    assert job(store, me, NOW + 12 * DAY + 1) is None


# ---- one short

def one_short(store, me, claims, **options):
    """Two and two: one below the five that a full plan needs."""
    return ops.go(store, me, claims, options.get("idea"), ENDS, 1, NOW, options.get("dice") or Dice(1, 1),
                  near="One short!")


def test_a_full_plan_that_misses_by_one_starts_a_chase():
    store, me = world_with_job()
    store.run("UPDATE players SET energy=10 WHERE id=?", me)
    result = one_short(store, me, ready(store, me))
    assert (result.need, sum(result.roll), result.near, result.success, result.chase) == (5, 4, True, True, True)
    assert (result.penalty, result.reward, result.delta, result.story) == (None, 1000, 0, "One short!")
    assert (job(store, me).state, job(store, me).chase["story"]) == ("chase", "One short!")
    assert store.player(me)["coins"] == 5000 and store.player(me)["jail_until"] == 0
    kept = {row["name"] for row in body.tools(store, me)}
    assert "موتور" in kept  # a strong tool only wears; a lost operation would have taken it


def test_after_a_near_miss_the_chase_decides():
    store, me = world_with_job()
    one_short(store, me, ready(store, me))
    end = ops.flee(store, job(store, me).id, False, ("Away!", "Caught!"), 1, NOW, Dice())
    assert (end.caught, end.delta) == (False, 1000) and end.story == "One short!\nAway!"
    store, me = world_with_job()
    one_short(store, me, ready(store, me))
    end = ops.flee(store, job(store, me).id, False, ("Away!", "Caught!"), 1, NOW, Dice(0, 0))
    assert (end.caught, end.delta, end.penalty) == (True, 500, "jail")


@pytest.mark.parametrize("solved, idea, dice", [
    (4, None, Dice(2, 2, 99)),  # one short, but the bags are still there
    (4, 4, Dice(1, 2, 99)),  # half a clever idea is not a solved obstacle
    (5, None, Dice(0, 1, 99)),  # two short
    (5, None, Dice(0, 0, 99)),  # a double one is always a disaster
])
def test_only_a_full_plan_that_is_one_short_gets_the_chase(solved, idea, dice):
    store, me = world_with_job()
    claims = ready(store, me, solved)
    store.run("UPDATE skills SET level=3 WHERE player_id=?", me)
    result = one_short(store, me, claims, idea=idea, dice=dice)
    assert (result.near, result.success, result.chase) == (False, False, False)
    assert result.story == "It failed!"


# ---- the pay for writing

def test_a_written_plan_that_wins_pays_a_tenth_more():
    store, me = world_with_job()
    result = ops.go(store, me, ready(store, me), None, ENDS, 1, NOW, Dice(), written=True)
    assert (result.reward, result.bonus, result.delta) == (1100, 100, 1100)
    assert store.player(me)["coins"] == 6100


def test_a_double_six_counts_before_the_pay_for_writing():
    store, me = world_with_job()
    result = ops.go(store, me, ready(store, me), None, ENDS, 1, NOW, Dice(5, 5), written=True)
    assert (result.reward, result.bonus) == (2200, 200)


def test_the_pay_for_writing_goes_into_the_chase():
    store, me = world_with_job()
    ops.go(store, me, ready(store, me, 3), None, ENDS, 1, NOW, Dice(), written=True)
    assert job(store, me).chase["reward"] == 1100
    end = ops.flee(store, job(store, me).id, False, ENDS, 1, NOW, Dice(0, 0))
    assert (end.bonus, end.delta) == (100, 550)


def test_a_written_plan_that_loses_pays_nothing():
    store, me = world_with_job()
    result = ops.go(store, me, ready(store, me), None, ENDS, 1, NOW, Dice(0, 1, 99), written=True)
    assert (result.reward, result.bonus, store.player(me)["coins"]) == (0, 0, 5000)
