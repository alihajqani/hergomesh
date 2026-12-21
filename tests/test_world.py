import json

import pytest

from hergomesh.game import seeds, world
from hergomesh.store import Store

NOW = 100_000.0


def city():
    store = Store(":memory:")
    world.seed(store)
    return store


def obstacle(name, *solutions, **more):
    return {"name": name, "solutions": list(solutions) or [
        {"type": "tool", "name": "طناب", "cost": 1}, {"type": "secret", "text": "درِ پشتی بازه"}], **more}


def draft(count=3, tier=3, **more):
    return {"title": "دزدیدن فانوس دریایی", "line": "یه فانوس ته اسکله", "kind": "theft",
            "tier": tier, "obstacles": [obstacle(f"مانع {i}") for i in range(count)], **more}


def test_seeding_twice_adds_nothing():
    store = city()
    count = lambda: [store.one(f"SELECT COUNT(*) FROM {t}")[0] for t in ("things", "scenes")]
    before = count()
    world.seed(store)
    assert count() == before and before[1] == len(seeds.SCENES) >= 20


def test_every_seed_scene_fits_its_tier():
    store = city()
    tiers = set()
    for row in store.all("SELECT id FROM scenes"):
        card = world.card(store, row["id"])
        obstacles, hidden, _ = world.TIERS[card["tier"]]
        tiers.add(card["tier"])
        assert len(card["obstacles"]) == obstacles, card["title"]
        assert sum(o["hidden"] for o in card["obstacles"]) == hidden, card["title"]
        for o in card["obstacles"]:
            assert 2 <= len(o["solutions"]) <= 3, (card["title"], o["name"])
            for s in o["solutions"]:
                assert s["type"] == "secret" or world.thing(store, s["id"])["type"] == s["type"]
    assert tiers == {1, 2, 3, 4, 5}


def test_every_ready_thing_is_used_or_is_a_body_skill():
    used = {part for scene in seeds.SCENES for _, solutions in scene["obstacles"] for part in solutions}
    for kind, name, *_ in seeds.THINGS:
        assert name in seeds.BODY or any(part.startswith(f"{kind}:{name}") for part in used), name


@pytest.mark.parametrize("name", ["لباس پيک", "لباس پيك", " لباس\u200cپیک ", "لباسپیک"])
def test_another_spelling_is_the_same_thing(name):
    store = city()
    known = world.find_thing(store, "tool", "لباس پیک")["id"]
    assert world.add_thing(store, "tool", name) == known


def test_a_draft_gets_the_numbers_of_its_tier():
    store = city()
    card = world.check_draft(store, draft(count=7, tier=3))
    assert len(card["obstacles"]) == 3 and sum(o["hidden"] for o in card["obstacles"]) == 1


def test_a_big_tier_with_few_obstacles_becomes_a_small_one():
    store = city()
    assert world.check_draft(store, draft(count=4, tier=5))["tier"] == 3
    assert world.check_draft(store, draft(count=2, tier=5))["tier"] == 2
    assert world.check_draft(store, draft(count=2, tier=1))["tier"] == 1


def test_at_least_one_obstacle_is_visible_and_hidden_ones_are_kept():
    store = city()
    plan = draft(count=3, tier=3)
    plan["obstacles"][0]["hidden"] = True
    assert [o["hidden"] for o in world.check_draft(store, plan)["obstacles"]] == [True, False, False]


@pytest.mark.parametrize("broken", [
    draft(count=1), draft(tier=9), draft(tier="3"), draft(title=""), draft(obstacles="x"), {}, [], None,
    draft(obstacles=[obstacle("الف", {"type": "tool", "name": "طناب"})] * 2),
    draft(obstacles=[obstacle("الف", {"type": "magic", "name": "ورد"}, {"type": "tool", "name": "طناب"})] * 2),
    draft(obstacles=[obstacle("الف", {"type": "tool", "name": "اسلحه"}, {"type": "tool", "name": "طناب"})] * 2),
    draft(obstacles=[obstacle("الف", {"type": "tool", "name": "تفنگ‌شکاری"}, {"type": "tool", "name": "طناب"})] * 2),
])
def test_a_draft_that_cannot_be_played_is_refused_and_leaves_nothing(broken):
    store = city()
    before = store.one("SELECT COUNT(*) FROM things")[0]
    with pytest.raises(ValueError):
        world.check_draft(store, broken)
    assert store.one("SELECT COUNT(*) FROM things")[0] == before


def test_contact_details_are_removed_from_a_draft():
    store = city()
    card = world.check_draft(store, draft(line="بیا t.me/x یا 09121234567 @me"))
    assert card["line"] == "بیا یا"


def test_a_stored_scene_can_be_found_by_its_words():
    store = city()
    scene_id = world.add_scene(store, world.check_draft(store, draft()), None, NOW)
    assert world.matching(store, "می‌خوام فانوس دریایی رو ببرم", limit=3)[0]["id"] == scene_id
    assert world.card(store, scene_id)["title"] == "دزدیدن فانوس دریایی"


def test_three_reports_hide_a_scene():
    store = city()
    scene_id = world.add_scene(store, world.check_draft(store, draft()), 1, NOW)
    assert not world.report_scene(store, scene_id, 1)
    assert not world.report_scene(store, scene_id, 1)
    assert not world.report_scene(store, scene_id, 2)
    assert world.report_scene(store, scene_id, 3)
    assert scene_id not in [row["id"] for row in world.matching(store, "فانوس دریایی")]


def test_reports_cannot_hide_the_ready_scenes():
    store = city()
    assert not any(world.report_scene(store, 1, player) for player in range(1, 6))
    assert world.scene(store, 1)["hidden"] == 0


def skills(*names, level=1):
    return [{"type": "skill", "name": name, "level": level} for name in names]


def test_a_big_scene_has_a_visible_obstacle_that_only_training_solves():
    store = city()
    plan = draft(count=6, tier=4)
    plan["obstacles"][3] = obstacle("دیوار بلند", *skills("زور"), {"type": "tool", "name": "طناب", "cost": 1},
                                    hidden=True)
    card = world.check_draft(store, plan)
    gate = card["obstacles"][3]
    assert (card["tier"], len(card["obstacles"]), gate["hidden"]) == (4, 5, False)
    assert [(s["type"], s["level"]) for s in gate["solutions"]] == [("skill", 3)]
    assert world.trained(gate) and sum(o["hidden"] for o in card["obstacles"]) == 1


def test_the_biggest_scene_needs_level_four():
    store = city()
    plan = draft(count=6, tier=5)
    plan["obstacles"][0] = obstacle("نگهبان‌ها", *skills("فن رزمی", "نفس", level=2))
    assert {s["level"] for s in world.check_draft(store, plan)["obstacles"][0]["solutions"]} == {4}


def test_a_big_scene_without_any_skill_becomes_a_middle_one():
    card = world.check_draft(city(), draft(count=6, tier=4))
    assert (card["tier"], len(card["obstacles"])) == (3, 3)


def test_every_big_ready_scene_has_a_visible_training_obstacle():
    store = city()
    for row in store.all("SELECT id FROM scenes WHERE tier>=4"):
        card = world.card(store, row["id"])
        gates = [o for o in card["obstacles"] if world.trained(o) and not o["hidden"]]
        assert gates and min(s["level"] for s in gates[0]["solutions"]) >= world.BIG_SKILL[card["tier"]], card["title"]


def test_seeding_again_brings_a_changed_ready_scene_up_to_date():
    store = city()
    bank = store.one("SELECT id, card FROM scenes WHERE title=?", "سرقت از بانک مرکزی محله")
    store.run("UPDATE scenes SET card=? WHERE id=?", bank["card"].replace("نگهبان دم در", "قدیمی"), bank["id"])
    world.seed(store)
    assert store.one("SELECT card FROM scenes WHERE id=?", bank["id"])["card"] == bank["card"]


def cheapest(store, card) -> int:
    """The coins of the cheapest way through a scene: a secret is free, and a skill counts only
    where nothing else works, because training costs days and not coins."""
    total = 0
    for o in card["obstacles"]:
        prices = [0 if s["type"] == "secret" else world.COSTS[world.thing(store, s["id"])["cost"]]
                  for s in o["solutions"] if s["type"] != "skill"]
        total += min(prices, default=0)
    return total


def test_no_ready_scene_costs_more_than_it_pays():
    store = city()
    for row in store.all("SELECT id FROM scenes"):
        card = world.card(store, row["id"])
        assert cheapest(store, card) <= world.TIERS[card["tier"]][2], card["title"]


def test_the_stone_lion_can_go_on_a_cheap_cart_that_is_no_vehicle():
    store = city()
    cart = world.find_thing(store, "tool", "گاری دستی")
    assert (world.COSTS[cart["cost"]], cart["vehicle"]) == (100, 0)
    lion = json.loads(store.one("SELECT card FROM scenes WHERE title=?", "دزدیدن شیر سنگی باغ اعیونی")["card"])
    assert {"type": "tool", "id": cart["id"]} in lion["obstacles"][1]["solutions"]


def test_a_ready_thing_that_a_player_named_first_gets_the_price_of_the_city():
    store = Store(":memory:")
    made = world.add_thing(store, "tool", "گاری دستی", cost=5, strong=True, vehicle=True)
    world.seed(store)
    cart = world.find_thing(store, "tool", "گاری دستی")
    assert (cart["id"], cart["cost"], cart["strong"], cart["vehicle"]) == (made, 2, 0, 0)


FROM_THE_TRIAL = {"دزدیدن مرغ همسایه": 1, "برداشتن میوه‌های دم‌دست بقالی": 1,
                  "دزدیدن مجسمه‌ی میدون و جا زدن خودت به‌جاش": 3, "راه انداختن باند و سردسته شدن": 3,
                  "جا زدن یه کاسه‌ی تقلبی به‌جای عتیقه به توریست": 2}


@pytest.mark.parametrize("title, tier", FROM_THE_TRIAL.items())
def test_a_scene_from_the_trial_is_ready_and_fair(title, tier):
    store = city()
    row = store.one("SELECT card FROM scenes WHERE title=? AND player_id IS NULL", title)
    card = json.loads(row["card"])
    assert card["tier"] == tier and card["who"]["name"]
    assert any(s["type"] == "secret" for o in card["obstacles"] for s in o["solutions"])
    for o in card["obstacles"]:
        reachable = [s for s in o["solutions"]
                     if s["type"] == "secret" or (s["type"] == "skill" and s["level"] <= 2)
                     or (s["type"] != "skill"
                         and world.COSTS[world.thing(store, s["id"])["cost"]] <= world.TIERS[tier][2])]
        assert len(reachable) >= 2, o["name"]
