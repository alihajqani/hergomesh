"""Players against players: the attack, the answer, the standing guard, the pursuit, and friends in jail."""

import json

import pytest

from fakes import Dice
from hergomesh.bot import texts as words
from hergomesh.bot.controller import Edit
from hergomesh.game import body, court, fights, offices, operations as ops, plans, seeds, watch, world
from hergomesh.game.rules import fa, odds
from hergomesh.referee import Verdict
from hergomesh.web.state import picture
from test_controller import GROUP, Town
from test_operations import DAY, NOW, give, ref, refused, scene_id
from test_places import city, newcomer

CAT, FOX = 20, 30
JAILBREAK = "فراری دادن عموکریم از بازداشتگاه"


def two(level=0):
    """A city with two players who are no longer safe, with every skill at one level."""
    store = city()
    cat, fox = newcomer(store, CAT), newcomer(store, FOX)
    store.run("UPDATE players SET dm=1, coins=1000, protected_until=0")
    store.run("UPDATE skills SET level=?", level)
    return store, cat, fox


def skill(store, player_id, name, level):
    store.run("INSERT INTO skills(player_id, thing_id, level) VALUES(?,?,?)"
              " ON CONFLICT DO UPDATE SET level=excluded.level", player_id, int(ref(store, name)[1:]), level)


def begin(store, cat, fox, kind="fight", now=NOW, **more):
    return fights.begin(store, cat, fox, kind, ("won", "lost"), 1, now, **more)


def end(store, fight_id, dice=(6, 5), now=NOW, rng=None):
    fight = fights.claim(store, fight_id, now)
    return fights.finish(store, fight, fights.weigh(store, fight), now, rng or Dice(), dice)


def attack(store, cat, fox, kind="fight", way="stand", dice=(6, 5), now=NOW, **more):
    fight_id = begin(store, cat, fox, kind, now, **more)
    if fights.get(store, fight_id)["state"] == "wait":
        fights.answer(store, fight_id, fox, way, now)
    return end(store, fight_id, dice, now)


def purse(store, player_id):
    return store.player(player_id)["coins"]


def energy(store, player_id, now=NOW):
    return store.energy(player_id, now)


# ---- the points

def test_the_chance_is_even_between_equals_and_moves_with_the_points():
    assert [fights.chance(a, d) for a, d in ((0, 0), (4, 0), (0, 4), (30, 0), (0, 30))] == [50, 70, 30, 85, 10]


def test_skills_a_tool_the_weakness_and_writing_count_for_the_attacker():
    store, cat, fox = two()
    assert fights.strength(store, cat, fox, "fight").total == 0
    skill(store, cat, "زور", 2)
    skill(store, cat, "فن رزمی", 3)
    assert fights.strength(store, cat, fox, "fight").total == 6  # the best one, not the sum
    give(store, cat, "نقاب", "دستگاه مه‌ساز")
    assert fights.strength(store, cat, fox, "fight").total == 8  # one tool
    store.run("INSERT INTO studied(player_id, target_id, used) VALUES(?,?,0)", cat, fox)
    assert fights.strength(store, cat, fox, "fight").total == 10
    assert fights.strength(store, cat, fox, "fight", written=True).total == 11


def test_the_answers_of_the_defender_differ():
    store, cat, fox = two()
    skill(store, fox, "زور", 2)
    skill(store, fox, "نفس", 1)
    give(store, fox, "بلندگوی دستی", "موتور")
    assert fights.defence(store, fox, "fight", "guard").total == 4  # no tool was picked
    watch.toggle(store, fox, int(ref(store, "بلندگوی دستی")[1:]))
    assert fights.defence(store, fox, "fight", "guard").total == 6
    assert fights.defence(store, fox, "fight", "stand").total == 7
    assert fights.defence(store, fox, "fight", "stand", written=True).total == 8
    assert fights.defence(store, fox, "fight", "run").total == 2 + 2 + fights.HEAD_START


@pytest.mark.parametrize("kind", list(seeds.FIGHTS))
def test_every_kind_knows_its_things_and_has_its_stories(kind):
    store, cat, fox = two()
    ready = seeds.FIGHTS[kind]
    for name in ready["skills"] + ready["shield"]:
        assert world.find_thing(store, "skill", name), name
    for name in ready["tools"] + ready["cover"] + ready["ride"]:
        assert world.find_thing(store, "tool", name), name
    for group in ("win", "lose", "gone", "cornered"):
        assert len(ready[group]) >= 2
        for story in ready[group]:
            told = story.format(actor="گربه", target="روباه")
            assert "{" not in told and "—" not in told
            assert "گربه" in told or "روباه" in told


# ---- beginning

def test_an_attack_costs_two_energy_and_waits_ten_minutes():
    store, cat, fox = two()
    fight = fights.get(store, begin(store, cat, fox))
    assert (fight["state"], fight["ends_at"]) == ("wait", NOW + fights.ANSWER_SECONDS)
    assert energy(store, cat) == 8 and purse(store, fox) == 1000
    assert fights.due(store, NOW + 1) == [] and fights.due(store, NOW + 600) == [fight["id"]]


def test_an_attack_ends_the_safety_of_a_new_player():
    store, cat, fox = two()
    store.run("UPDATE players SET protected_until=? WHERE id=?", NOW + DAY, cat)
    begin(store, cat, fox)
    assert store.player(cat)["protected_until"] == 0


def test_what_cannot_be_attacked():
    store, cat, fox = two()
    crow = newcomer(store, 40)
    store.run("UPDATE players SET protected_until=0")
    refused("self_target", begin, store, cat, cat)
    refused("unknown_target", begin, store, cat, 999)
    refused("unknown_fight", begin, store, cat, fox, "war")
    store.run("UPDATE players SET protected_until=? WHERE id=?", NOW + 1, fox)
    refused("target_protected", begin, store, cat, fox)
    store.run("UPDATE players SET protected_until=0, energy=1, energy_at=?", NOW)
    refused("no_energy", begin, store, cat, fox)
    store.run("UPDATE players SET energy=10")
    begin(store, cat, fox)
    refused("in_fight", begin, store, cat, crow)
    refused("target_in_fight", begin, store, crow, fox)
    refused("target_repeat", plans.find_target, store, store.player(cat), "", fox, NOW)
    assert energy(store, cat) == 8 and energy(store, crow) == 10


def test_somebody_who_is_away_can_only_lose_what_is_at_home():
    store, cat, fox = two()
    for column in ("jail_until", "hospital_until"):
        store.run(f"UPDATE players SET {column}=? WHERE id=?", NOW + 900, fox)
        refused("target_away", begin, store, cat, fox, "fight")
        store.run(f"UPDATE players SET {column}=0 WHERE id=?", fox)
    store.run("UPDATE players SET jail_until=? WHERE id=?", NOW + 900, fox)
    fight = fights.get(store, begin(store, cat, fox, "burglary"))
    assert (fight["state"], fight["way"]) == ("ready", "guard")  # nobody is at home to answer


@pytest.mark.parametrize("change", ["dm=0", "hospital_until=1e12"])
def test_who_cannot_answer_is_not_waited_for(change):
    store, cat, fox = two()
    store.run(f"UPDATE players SET {change} WHERE id=?", fox)
    assert fights.get(store, begin(store, cat, fox, "burglary"))["state"] == "ready"


def test_do_not_disturb_leaves_it_to_the_guard():
    store, cat, fox = two()
    assert watch.quiet(store, fox) is False
    watch.toggle_quiet(store, fox)
    assert watch.quiet(store, fox) and fights.get(store, begin(store, cat, fox))["state"] == "ready"


def test_nobody_is_attacked_more_than_three_times_a_day():
    store, cat, fox = two()
    others = [newcomer(store, 50 + n) for n in range(3)]
    store.run("UPDATE players SET protected_until=0, dm=0")
    for other in others:
        attack(store, other, fox, "prank")
    refused("target_full", begin, store, cat, fox)
    refused("target_full", plans.find_target, store, store.player(cat), "", fox, NOW)
    assert begin(store, cat, fox, now=NOW + DAY + 1)


# ---- the end

def test_a_won_fight_takes_a_fifth_and_at_most_250():
    store, cat, fox = two()
    result = attack(store, cat, fox)
    assert (result.success, result.story, result.delta) == (True, "won", 200)
    assert (purse(store, cat), purse(store, fox)) == (1200, 800)
    row = store.one("SELECT * FROM actions WHERE id=?", result.action_id)
    assert (row["kind"], row["target_id"], row["success"]) == ("attack", fox, 1)
    store.run("UPDATE players SET coins=90000 WHERE id=?", fox)
    assert attack(store, cat, fox, now=NOW + DAY + 1).delta == 250


def test_a_prank_takes_half_of_that_and_costs_nothing_when_lost():
    store, cat, fox = two()
    assert attack(store, cat, fox, "prank").delta == 100
    result = attack(store, cat, fox, "prank", dice=(1, 1), now=NOW + DAY + 1)
    player = store.player(cat)
    assert not result.success and result.penalty is None and player["jail_until"] == player["hospital_until"] == 0


def test_who_loses_a_fight_goes_to_hospital_and_a_burglar_to_jail():
    store, cat, fox = two()
    result = attack(store, cat, fox, dice=(1, 2))
    assert (result.penalty, result.story) == ("hospital", "lost")
    assert store.player(cat)["hospital_until"] == NOW + 1800 and purse(store, fox) == 1000
    later = NOW + DAY + 1
    assert attack(store, cat, fox, "burglary", dice=(1, 1), now=later).penalty == "jail"


def test_nobody_is_hurt_when_the_other_one_ran_away():
    store, cat, fox = two()
    result = attack(store, cat, fox, way="run", dice=(1, 1))
    assert not result.success and result.penalty is None
    assert result.story != "lost" and store.player(fox)["nickname"] in result.story


def test_a_used_weakness_is_replaced_only_after_a_won_attack():
    store, cat, fox = two()
    weak = body.weakness(store, fox)
    fights.learn(store, cat, fox)
    assert fights.known(store, cat, fox) == weak
    attack(store, cat, fox, dice=(1, 2))
    assert body.weakness(store, fox) == weak
    result = attack(store, cat, fox, now=NOW + DAY + 1)
    assert result.weak == weak and body.weakness(store, fox) != weak
    assert fights.known(store, cat, fox) is None


def test_the_tool_of_the_attacker_wears_and_that_of_the_defender_does_not():
    store, cat, fox = two()
    give(store, cat, "نقاب")
    give(store, fox, "اسپری رنگ")
    attack(store, cat, fox)
    assert not body.tools(store, cat) and [t["name"] for t in body.tools(store, fox)] == ["اسپری رنگ"]


def test_a_bounty_goes_to_who_wins():
    store, cat, fox = two()
    crow = newcomer(store, 40)
    plans.place_bounty(store, crow, store.player(fox)["nickname"], 100, NOW)
    assert attack(store, cat, fox).bounty == 90 and purse(store, cat) == 1290


def test_an_answer_counts_once_and_only_from_the_one_who_is_attacked():
    store, cat, fox = two()
    fight_id = begin(store, cat, fox)
    refused("fight_late", fights.answer, store, fight_id, cat, "run", NOW)
    refused("fight_late", fights.answer, store, fight_id, fox, "guard", NOW)
    fights.answer(store, fight_id, fox, "run", NOW)
    refused("fight_late", fights.answer, store, fight_id, fox, "stand", NOW)
    assert fights.claim(store, fight_id, NOW) and fights.claim(store, fight_id, NOW) is None


def test_an_attacker_who_went_to_jail_meanwhile_gets_the_energy_back():
    store, cat, fox = two()
    fight_id = begin(store, cat, fox)
    store.run("UPDATE players SET jail_until=? WHERE id=?", NOW + 900, cat)
    fight = fights.claim(store, fight_id, NOW + 600)
    refused("interrupted", fights.check_on, store, fight, NOW + 600)
    fights.release(store, fight_id)
    fights.release(store, fight_id)  # only once
    assert energy(store, cat) == 10 and purse(store, fox) == 1000
    store.run("UPDATE players SET jail_until=0")
    assert begin(store, cat, fox, now=NOW + 700)  # it did not count as today's attack


def test_a_ready_story_fits_what_the_other_one_did():
    store, cat, fox = two()
    ready = [story.format(actor=store.player(cat)["nickname"], target=store.player(fox)["nickname"])
             for story in seeds.FIGHTS["burglary"]["cornered"]]
    fight_id = fights.begin(store, cat, fox, "burglary", ("won", "lost"), 3, NOW)
    fights.answer(store, fight_id, fox, "run", NOW)
    result = end(store, fight_id)
    assert result.success and result.story in ready
    assert attack(store, cat, fox, way="run", now=NOW + DAY + 1).story == "won"  # the referee told this one


# ---- the pursuit

def robbed(kind="burglary"):
    store, cat, fox = two()
    result = attack(store, cat, fox, kind)
    return store, cat, fox, result.fight_id


def test_who_is_caught_gives_the_coins_back():
    store, cat, fox, fight_id = robbed()
    outcome = fights.catch(store, fight_id, fox, NOW + 60, Dice(), (6, 6))
    assert outcome.success and outcome.delta == 200
    assert (purse(store, cat), purse(store, fox)) == (1000, 1000)
    assert store.player(cat)["hospital_until"] == NOW + 60 + 1800 and energy(store, fox) == 9
    refused("chase_over", fights.catch, store, fight_id, fox, NOW + 61, Dice(), (6, 6))


def test_who_spent_the_coins_gives_back_what_is_left():
    store, cat, fox, fight_id = robbed()
    store.run("UPDATE players SET coins=30 WHERE id=?", cat)
    assert fights.catch(store, fight_id, fox, NOW, Dice(), (6, 6)).delta == 30
    assert (purse(store, cat), purse(store, fox)) == (0, 830)


def test_the_pursuit_is_a_race_of_breath_and_wheels():
    store, cat, fox, fight_id = robbed()
    assert fights.race(store, fight_id, fox, NOW).chance == odds(7)
    skill(store, fox, "نفس", 2)
    give(store, fox, "موتور")
    faster = fights.race(store, fight_id, fox, NOW).chance
    skill(store, cat, "نفس", 5)
    assert faster > odds(7) > fights.race(store, fight_id, fox, NOW).chance


def test_who_gets_away_keeps_the_coins_and_there_is_one_try():
    store, cat, fox, fight_id = robbed()
    assert not fights.catch(store, fight_id, fox, NOW, Dice(), (1, 1)).success
    assert purse(store, cat) == 1200 and store.player(cat)["hospital_until"] == 0
    refused("chase_over", fights.race, store, fight_id, fox, NOW)


def test_what_a_pursuit_needs():
    store, cat, fox, fight_id = robbed()
    refused("chase_over", fights.race, store, fight_id, cat, NOW)
    refused("chase_over", fights.race, store, fight_id, fox, NOW + fights.ANSWER_SECONDS)
    store.run("UPDATE players SET energy=0, energy_at=? WHERE id=?", NOW, fox)
    refused("no_energy", fights.race, store, fight_id, fox, NOW)
    lost = begin(store, fox, cat, now=NOW + 7200)
    fights.answer(store, lost, cat, "stand", NOW + 7200)
    end(store, lost, (1, 2), NOW + 7200)
    refused("chase_over", fights.race, store, lost, cat, NOW + 7200)


def test_the_same_coins_do_not_come_back_twice():
    store, cat, fox, fight_id = robbed()
    hood = store.neighborhood_for_chat(GROUP)["id"]
    store.run("UPDATE players SET neighborhood_id=?", hood)
    action = fights.get(store, fight_id)["action_id"]
    fights.catch(store, fight_id, fox, NOW, Dice(), (6, 6))
    refused("got_back", court.open_lawsuit, store, fox, action, NOW)

    store, cat, fox, fight_id = robbed()
    hood = store.neighborhood_for_chat(GROUP)["id"]
    store.run("UPDATE players SET neighborhood_id=?", hood)
    court.open_lawsuit(store, fox, fights.get(store, fight_id)["action_id"], NOW)
    refused("in_court", fights.race, store, fight_id, fox, NOW)
    refused("in_court", fights.catch, store, fight_id, fox, NOW, Dice(), (6, 6))


# ---- the standing guard

def test_the_guard_carries_at_most_two_tools_that_are_still_there():
    store, cat, fox = two()
    give(store, fox, "نقاب", "اسپری رنگ", "موتور")
    mask, spray, bike = (int(ref(store, name)[1:]) for name in ("نقاب", "اسپری رنگ", "موتور"))
    for thing in (mask, spray):
        watch.toggle(store, fox, thing)
    refused("watch_full", watch.toggle, store, fox, bike)
    watch.toggle(store, fox, mask)
    watch.toggle(store, fox, bike)
    assert watch.tools(store, fox) == [spray, bike] or watch.tools(store, fox) == [bike, spray]
    store.run("DELETE FROM tools WHERE thing_id=?", spray)
    assert watch.tools(store, fox) == [bike]
    watch.toggle(store, fox, bike)
    refused("unknown_thing", watch.toggle, store, fox, spray)


def test_do_not_disturb_counts_for_an_office_too():
    store, cat, fox = two()
    store.run("UPDATE players SET coins=5000")
    offices.take(store, fox, scene_id(store), NOW)
    job = ops.start(store, cat, scene_id(store), NOW)
    assert offices.watcher(store, job, job.hood, NOW)
    watch.toggle_quiet(store, fox)
    assert offices.watcher(store, job, job.hood, NOW) is None


# ---- a friend in jail

def with_prisoner():
    store, cat, fox = two()
    store.run("UPDATE players SET jail_until=? WHERE id=?", NOW + 1800, fox)
    return store, cat, fox


def all_ready(store, cat):
    give(store, cat, "کارت شناسایی تقلبی")
    skill(store, cat, "قفل‌بازکنی", 2)
    skill(store, cat, "رانندگی", 2)


def test_a_friend_is_freed_like_a_job_of_the_city_but_for_no_coins():
    store, cat, fox = with_prisoner()
    name = store.player(fox)["nickname"]
    job = ops.start(store, cat, scene_id(store, JAILBREAK), NOW, friend=fox)
    assert name in job.card["title"] and "عموکریم" not in json.dumps(job.card, ensure_ascii=False)
    assert world.reward(job.card) == 0 and not ops.movable(job)
    all_ready(store, cat)
    claims = ops.listed(store, job)
    assert len(claims) == 3
    result = ops.go(store, cat, claims, None, ("won", "lost"), 1, NOW + 60, Dice(), (6, 6), written=True)
    assert result.success and result.freed == {"id": fox, "name": name, "free": True}
    assert result.delta == 0 and not result.doubled and purse(store, cat) == 1000
    assert store.player(fox)["jail_until"] == 0


def test_the_same_player_can_free_another_friend_the_same_week():
    store, cat, fox = with_prisoner()
    for _ in range(2):
        store.run("UPDATE players SET jail_until=? WHERE id=?", NOW + 1800, fox)
        ops.start(store, cat, scene_id(store, JAILBREAK), NOW, friend=fox)
        all_ready(store, cat)
        job = ops.current(store, cat, NOW)
        job.seen = list(range(len(job.card["obstacles"])))
        ops.go(store, cat, ops.listed(store, job), None, ("won", "lost"), 1, NOW, Dice(), (6, 6))
        while (left := ops.current(store, cat, NOW)):  # the added obstacle leads to a chase
            ops.flee(store, left.id, False, ("a", "b"), 1, NOW, Dice(), (6, 6))
        assert store.player(fox)["jail_until"] == 0


def test_the_friend_is_free_even_when_the_helper_is_caught_after_it():
    store, cat, fox = with_prisoner()
    ops.start(store, cat, scene_id(store, JAILBREAK), NOW, friend=fox)
    result = ops.go(store, cat, {}, None, ("won", "lost"), 1, NOW, Dice(), (6, 6))
    assert result.chase and store.player(fox)["jail_until"] > NOW
    result = ops.flee(store, ops.current(store, cat, NOW).id, False, ("away", "caught"), 1, NOW, Dice(), (1, 1))
    assert result.caught and result.freed["free"] and store.player(fox)["jail_until"] == 0
    assert store.player(cat)["jail_until"] > NOW


def test_nobody_needs_help_who_is_already_out():
    store, cat, fox = with_prisoner()
    refused("self_target", ops.start, store, cat, scene_id(store, JAILBREAK), NOW, friend=cat)
    ops.start(store, cat, scene_id(store, JAILBREAK), NOW, friend=fox)
    store.run("UPDATE players SET jail_until=0 WHERE id=?", fox)
    before = energy(store, cat)
    refused("friend_out", ops.go, store, cat, {}, None, ("won", "lost"), 1, NOW, Dice(), (6, 6))
    refused("friend_out", ops.scout_odds, store, cat, NOW)
    assert energy(store, cat) == before
    ops.drop(store, cat, NOW)
    refused("not_jailed", ops.start, store, cat, scene_id(store, JAILBREAK), NOW, friend=fox)


# ---- as the players see it

def town_of_two(**options):
    town = Town(start=NOW, **options)
    for tg_id in (CAT, FOX):
        town.dm(tg_id, "/start")
    town.store.run("UPDATE players SET coins=1000, protected_until=0, energy=10")
    town.store.run("UPDATE skills SET level=0")
    town.store.run("INSERT OR IGNORE INTO openings(player_id, way) SELECT id, 'run' FROM players")
    town.store.run("UPDATE openings SET way='run'")
    town.sent.clear()
    return town


def tap(town, tg_id, data):
    return town.tap(tg_id, data, chat=tg_id)


def person(town, tg_id):
    return town.player(tg_id)


def to(town, tg_id):
    return [m for m in town.sent if m.chat_id == tg_id]


def fight_of(town):
    return town.store.one("SELECT * FROM fights ORDER BY id DESC")


def strike(town, kind="fight"):
    tap(town, CAT, f"attack:{person(town, FOX)['id']}:{kind}")
    return fight_of(town)["id"]


def test_the_card_of_a_player_leads_to_an_attack():
    town = town_of_two()
    fox = person(town, FOX)
    tap(town, CAT, f"who:{fox['id']}")
    assert f"fight:{fox['id']}" in town.buttons(town.sent[-1])
    tap(town, CAT, f"fight:{fox['id']}")
    assert {f"attack:{fox['id']}:{kind}" for kind in seeds.FIGHTS} < set(town.buttons(town.sent[-1]))
    assert f"study:{fox['id']}" in town.buttons(town.sent[-1])


def test_an_attack_with_an_answer_by_button():
    town = town_of_two()
    fight_id = strike(town)
    alarm = to(town, FOX)[-1]
    assert person(town, CAT)["nickname"] in alarm.text and not town.rolled
    assert {f"face:{fight_id}:stand", f"face:{fight_id}:run"} == set(town.buttons(alarm))
    town.app.rng.numbers = [5, 4]
    tap(town, FOX, f"face:{fight_id}:stand")
    assert [chat for chat, _ in town.rolled] == [CAT, CAT]
    assert person(town, CAT)["coins"] == 1200 and person(town, FOX)["coins"] == 800
    assert f"pursue:{fight_id}" in town.buttons(to(town, FOX)[-1])
    assert town.tap(FOX, f"face:{fight_id}:run", chat=FOX) == words.REFUSED["fight_late"]


def test_without_an_answer_the_guard_decides_after_ten_minutes():
    town = town_of_two()
    strike(town)
    town.tick(fights.ANSWER_SECONDS - 1)
    assert not town.rolled
    town.tick(1)
    town.tick()
    assert len(town.rolled) == 2 and fight_of(town)["way"] == "guard"


def test_an_alarm_that_does_not_arrive_is_not_waited_for():
    town = town_of_two()
    deliver = town.app.out

    async def out(message):
        return None if message.chat_id == FOX else await deliver(message)

    town.app.out = out
    strike(town)
    assert len(town.rolled) == 2 and fight_of(town)["way"] == "guard"


def test_a_written_attack_is_told_by_the_referee():
    town = town_of_two()
    town.referee.verdict = Verdict(True, "attack", 2, "گرفت!", "نگرفت!", layer=1)
    text = f"می‌پرم جلوی #{person(town, FOX)['nickname']} و داد می‌زنم"
    town.dm(CAT, text)
    fight = fight_of(town)
    assert (fight["kind"], fight["state"]) == ("fight", "wait") and person(town, CAT)["energy"] == 8
    assert "داد می‌زنم" not in "\n".join(m.text for m in to(town, FOX))  # nobody reads another player's words
    town.app.rng.numbers = [5, 4]
    tap(town, FOX, f"face:{fight['id']}:stand")
    assert "گرفت!" in to(town, CAT)[-1].text and "گرفت!" in to(town, FOX)[-1].text


def test_a_written_attack_that_is_refused_costs_its_energy():
    town = town_of_two()
    town.referee.verdict = Verdict(False, "other", 1, "", "", layer=1)
    town.dm(CAT, f"یه چیز زشت به #{person(town, FOX)['nickname']}")
    assert fight_of(town) is None and person(town, CAT)["energy"] == 8 and not to(town, FOX)


def test_a_bad_target_costs_no_request():
    town = town_of_two()
    town.dm(CAT, "می‌زنم #هیچکس")
    assert words.REFUSED["unknown_target"] in to(town, CAT)[-1].text and not town.referee.plans


def test_a_text_about_somebody_in_jail_shows_what_can_be_done():
    town = town_of_two()
    fox = person(town, FOX)
    town.store.run("UPDATE players SET jail_until=? WHERE id=?", town.now + 900, fox["id"])
    town.dm(CAT, f"#{fox['nickname']} رو فراری می‌دم")
    assert f"free:{fox['id']}" in town.buttons(to(town, CAT)[-1])
    assert not town.referee.plans and person(town, CAT)["energy"] == 10


def test_a_written_answer_is_the_defence():
    town = town_of_two()
    fight_id = strike(town)
    town.referee.verdict = Verdict(True, "attack", 2, "قابلمه جواب داد.", "قابلمه سوراخ بود.", layer=1)
    town.app.rng.numbers = [0, 1]
    town.dm(FOX, "با قابلمه وایمیستم جلوش")
    fight = fights.get(town.store, fight_id)
    assert fight["way"] == "stand" and len(town.rolled) == 2
    assert "قابلمه جواب داد." in to(town, CAT)[-1].text + to(town, FOX)[-1].text
    assert person(town, FOX)["energy"] == 10 and person(town, CAT)["hospital_until"] > town.now


def test_an_answer_that_is_refused_can_be_written_again():
    town = town_of_two()
    fight_id = strike(town)
    town.referee.verdict = Verdict(False, "other", 1, "", "", layer=1)
    town.dm(FOX, "یه چیز زشت")
    assert fights.get(town.store, fight_id)["state"] == "wait" and person(town, FOX)["energy"] == 10
    assert f"face:{fight_id}:stand" in town.buttons(to(town, FOX)[-1])


def test_the_clock_waits_while_the_referee_reads_the_answer():
    town = town_of_two()
    fight_id = strike(town)
    fox = person(town, FOX)["id"]
    town.store.busy.add(fox)
    town.tick(fights.ANSWER_SECONDS + 5)
    assert not town.rolled
    town.store.busy.discard(fox)
    town.tick()
    assert len(town.rolled) == 2 and fights.get(town.store, fight_id)["way"] == "guard"


def test_commands_and_keys_still_work_during_an_attack():
    town = town_of_two()
    strike(town)
    town.dm(FOX, words.KEY_ME)
    assert fight_of(town)["state"] == "wait" and "🪪" in to(town, FOX)[-1].text


def test_a_busy_attacker_is_tried_again():
    town = town_of_two()
    fight_id = strike(town)
    cat = person(town, CAT)["id"]
    town.store.busy.add(cat)
    tap(town, FOX, f"face:{fight_id}:stand")
    assert not town.rolled
    town.store.busy.discard(cat)
    town.tick()
    assert len(town.rolled) == 2


def test_a_restart_in_the_middle_keeps_the_fight():
    town = town_of_two()
    strike(town)
    town.store.run("UPDATE fights SET state='rolling'")
    again = Town(store=town.store, start=town.now)
    again.run(again.app.recover())
    again.tick()
    assert len(again.rolled) == 2 and fight_of(town)["state"] in ("chase", "done")


def test_an_error_gives_the_energy_back(monkeypatch):
    town = town_of_two()
    fight_id = strike(town)

    def broken(*args, **kwargs):
        raise RuntimeError("bug")

    monkeypatch.setattr(fights, "finish", broken)
    tap(town, FOX, f"face:{fight_id}:stand")
    assert person(town, CAT)["energy"] == 10 and fights.get(town.store, fight_id)["state"] == "void"
    town.tick()
    assert len(town.rolled) == 2


def test_the_victim_runs_after_the_thief():
    town = town_of_two()
    fight_id = strike(town, "burglary")
    town.app.rng.numbers = [5, 4]
    tap(town, FOX, f"face:{fight_id}:stand")
    town.app.rng.numbers = [5, 5]
    tap(town, FOX, f"pursue:{fight_id}")
    assert [chat for chat, _ in town.rolled] == [CAT, CAT, FOX, FOX]
    assert person(town, CAT)["coins"] == person(town, FOX)["coins"] == 1000
    assert fa(200) in to(town, FOX)[-1].text and "بیمارستان" in to(town, CAT)[-1].text
    assert tap(town, FOX, f"pursue:{fight_id}") == words.REFUSED["chase_over"]


def test_studying_somebody_finds_the_weakness():
    town = town_of_two()
    fox = person(town, FOX)["id"]
    town.app.rng.numbers = [0, 1]
    tap(town, CAT, f"study:{fox}")
    assert fights.known(town.store, person(town, CAT)["id"], fox) is None
    town.app.rng.numbers = [5, 4]
    tap(town, CAT, f"study:{fox}")
    weak = body.weakness(town.store, fox)
    assert weak in to(town, CAT)[-1].text and person(town, CAT)["energy"] == 8
    assert tap(town, CAT, f"study:{fox}") == words.REFUSED["weak_known"]


def test_the_guard_is_set_on_a_screen():
    town = town_of_two()
    give(town.store, person(town, FOX)["id"], "نقاب")
    town.dm(FOX, "/me")
    assert "watch" in town.buttons(to(town, FOX)[-1])
    tap(town, FOX, "watch")
    mask = int(ref(town.store, "نقاب")[1:])
    assert {f"post:{mask}", "quiet"} <= set(town.buttons(to(town, FOX)[-1]))
    tap(town, FOX, f"post:{mask}")
    tap(town, FOX, "quiet")
    fox = person(town, FOX)["id"]
    assert watch.tools(town.store, fox) == [mask] and watch.quiet(town.store, fox)


def test_a_friend_is_freed_by_buttons_and_hears_who_did_it():
    town = town_of_two()
    cat, fox = person(town, CAT), person(town, FOX)
    town.store.run("UPDATE players SET jail_until=? WHERE id=?", town.now + 1800, fox["id"])
    tap(town, CAT, f"free:{fox['id']}")
    card = to(town, CAT)[-1]
    assert fox["nickname"] in card.text and f"💰 {fa(0)} سکه" not in card.text and "places" not in town.buttons(card)
    all_ready(town.store, cat["id"])
    town.app.rng.numbers = [5, 5]
    tap(town, CAT, "went")
    result = to(town, CAT)[-1].text
    assert person(town, FOX)["jail_until"] == 0 and fox["nickname"] in result and f"+{fa(0)}" not in result
    assert cat["nickname"] in to(town, FOX)[-1].text


def test_the_page_shows_both_sides_and_no_secret():
    town = town_of_two()
    fight_id = strike(town)
    cat, fox = (picture(town.app, person(town, tg_id)) for tg_id in (CAT, FOX))
    assert fox["fight"]["id"] == fight_id and fox["fight"]["left"] == fights.ANSWER_SECONDS
    assert cat["fight"] is None and cat["strike"]["name"] == person(town, FOX)["nickname"]
    assert body.weakness(town.store, person(town, FOX)["id"]) not in json.dumps(cat, ensure_ascii=False)
    town.app.rng.numbers = [5, 4]
    tap(town, FOX, f"face:{fight_id}:stand")
    fox = picture(town.app, person(town, FOX))
    assert fox["fight"] is None and fox["pursuit"] == {
        "id": fight_id, "name": person(town, CAT)["nickname"], "coins": 200, "left": fights.ANSWER_SECONDS}
    assert fox["me"]["watch"] == {"quiet": False, "tools": []}


def test_the_owner_sees_how_many_attacks_got_an_answer():
    town = town_of_two()
    fight_id = strike(town)
    tap(town, FOX, f"face:{fight_id}:run")
    town.dm(CAT, "/start")
    from hergomesh import stats
    assert stats.report(town.store, town.now)["answered"] == (100, 1)


def test_the_alarm_edits_into_the_answer():
    town = town_of_two()
    fight_id = strike(town)
    town.tap(FOX, f"face:{fight_id}:run", chat=FOX, message_id=5)
    assert any(isinstance(m, Edit) and m.message_id == 5 and not m.buttons for m in to(town, FOX))
