"""The night newspaper: what is in it, who gets it, and what a restart leaves."""

import asyncio

from fakes import FakeReferee
from hergomesh import news, paper
from hergomesh.bot import texts as words
from hergomesh.bot.messages import Edit
from hergomesh.game import daily, places, plans
from hergomesh.store import Store
from hergomesh.web.state import picture
from test_controller import GROUP, Town
from test_daily import CAT, DAY, FOX, TODAY, solve

EVENING = TODAY * DAY + 18 * 3600.0


def newsroom(stories=1):
    store = Store(":memory:")
    player = store.create_player(1, "Cat", now=0)["id"]
    ids = [news.record(store, player, "other", f"story {i}", i * 10, EVENING - 60) for i in range(stories)]
    return store, player, ids


def printed(store, story=None, now=EVENING):
    if not paper.make(store, now):
        return None
    asyncio.run(paper.narrate(store, FakeReferee(story=story), paper.today(now)))
    return paper.text(store, paper.last(store))


def city(*tg_ids, hour=18, **options):
    """Players who were here today, a story, and the time just before the paper."""
    place = Town(start=TODAY * DAY + 10 * 3600.0, **options)
    for tg_id in tg_ids:
        place.dm(tg_id, "/start")
        place.store.run("INSERT OR IGNORE INTO seen(player_id, day) VALUES(?,?)", place.player(tg_id)["id"], TODAY)
    news.record(place.store, place.player(tg_ids[0])["id"], "other", "a story", 5, place.now)
    place.now = TODAY * DAY + hour * 3600.0
    return place


def papers(messages):
    return [m.chat_id for m in messages if m.text.startswith("📰")]


# ---- what is in it

def test_the_five_best_stories_without_the_hidden_ones():
    store, _, ids = newsroom(7)
    news.hide(store, ids[6])
    text = printed(store)
    assert [line for line in text.splitlines() if "story" in line] == [f"• story {i}" for i in (5, 4, 3, 2, 1)]


def test_the_narrator_tells_the_stories():
    text = printed(newsroom()[0], story="Headline")
    assert "Headline" in text and "• story" not in text


def test_a_quiet_day_has_no_paper():
    assert printed(newsroom()[0], now=EVENING + 2 * DAY) is None


def test_the_answer_of_yesterday_is_printed_even_on_a_quiet_day():
    store, player, _ = newsroom(0)
    solve(store, player, TODAY - 1, EVENING - DAY + 3 * 3600)
    text, yesterday = printed(store), daily.case(TODAY - 1)
    assert text and yesterday.kit[daily.solution(yesterday)[0]]["name"] in text


def test_a_story_that_is_hidden_later_leaves_the_paper():
    store, _, ids = newsroom(2)
    printed(store, story="Both of them")
    news.hide(store, ids[1])
    text = paper.text(store, paper.last(store))
    assert "Both of them" not in text and "story 1" not in text and "• story 0" in text


def test_the_city_the_puzzle_and_the_wanted_have_their_place():
    store, player, _ = newsroom()
    other = store.create_player(2, "Fox", now=0)["id"]
    solve(store, player, TODAY - 1, EVENING - DAY)
    solve(store, player, TODAY, EVENING - 60)
    plans.place_bounty(store, other, "Cat", 200, EVENING - 60)
    scene = store.one("SELECT id FROM scenes LIMIT 1")
    if not scene:
        from hergomesh.game import world
        world.seed(store)
        scene = store.one("SELECT id FROM scenes WHERE title LIKE '%طلافروشی%'")
    places.harden(store, scene["id"], 1, [], EVENING - 60)
    text = printed(store)
    yesterday = daily.case(TODAY - 1)
    assert daily.case(TODAY).title in text and yesterday.kit[daily.solution(yesterday)[0]]["name"] in text
    assert "Cat" in text and words.PAPER_CITY in text and words.PAPER_WANTED in text


def test_todays_answer_is_not_printed_while_the_day_goes_on():
    store, player, _ = newsroom()
    solve(store, player, TODAY, EVENING - 60)
    text = printed(store)
    case = daily.case(TODAY)
    assert not any(case.kit[i]["name"] in text for i in daily.solution(case))


def test_the_puzzle_alone_makes_a_paper():
    store, player, _ = newsroom(0)
    solve(store, player, TODAY, EVENING - 60)
    assert daily.case(TODAY).title in printed(store)


def test_it_fits_in_one_telegram_message():
    store, player, _ = newsroom(0)
    for i in range(5):
        news.record(store, player, "heist", "b" * 1500, i, EVENING - 5)
    assert len(printed(store)) < 4000
    store.run("DELETE FROM papers")
    assert len(printed(store, story="c" * 1500)) < 4000


# ---- who gets it

def test_players_without_a_group_get_it_and_the_group_gets_one():
    place = city(CAT, FOX)
    place.group(FOX, "/here")
    out = place.tick()
    assert sorted(papers(out)) == [GROUP, CAT] and papers(place.tick(60)) == []


def test_the_channel_gets_it_too():
    place = city(CAT, news_channel_id=-900)
    assert sorted(papers(place.tick())) == [-900, CAT]


def test_who_said_no_or_has_been_away_is_left_alone():
    place = city(CAT, FOX, 40)
    place.tap(FOX, "delivery", chat=FOX)
    place.store.run("UPDATE seen SET day=day-? WHERE player_id=?", paper.AWAY, place.player(40)["id"])
    assert papers(place.tick()) == [CAT]
    place.tap(FOX, "delivery", chat=FOX)  # and back again
    assert paper.wanted(place.store, place.player(FOX)["id"])


def test_banned_players_and_closed_chats_are_left_alone():
    place = city(CAT, FOX, 40)
    place.store.run("UPDATE players SET banned=1 WHERE tg_id=?", FOX)
    place.store.run("UPDATE players SET dm=0 WHERE tg_id=40")
    assert papers(place.tick()) == [CAT]


def test_overlapping_ticks_send_it_once():
    place = city(CAT)

    async def both():
        await asyncio.gather(place.app.tick(), place.app.tick())
    before = len(place.sent)
    asyncio.run(both())
    assert papers(place.sent[before:]) == [CAT]


def test_after_a_restart_the_rest_of_the_city_gets_it():
    place = city(CAT, FOX)
    send = place.app.out

    async def stops(message):
        if message.text.startswith("📰") and papers(place.sent):
            raise KeyboardInterrupt
        return await send(message)
    place.app.out = stops
    try:
        place.tick()
    except KeyboardInterrupt:
        pass
    first = papers(place.sent)
    again = Town(place.store, start=place.now + 30)
    second = papers(again.tick())
    assert len(first) == 1 and len(first + second) <= 2 and set(first).isdisjoint(second)
    assert papers(again.tick(60)) == []


def test_it_waits_while_telegram_cannot_be_reached():
    place = city(CAT)

    class Link:
        down = True

        def outages(self):
            return []
    place.app.link = Link()
    assert papers(place.tick()) == []
    place.app.link.down = False
    assert papers(place.tick(60)) == [CAT]


def test_the_paper_of_the_old_version_is_not_sent_again():
    place = city(CAT)
    place.store.meta_set("paper_day", paper.date(place.now))
    assert papers(place.tick()) == []


def test_an_old_paper_is_not_sent_the_next_day():
    place = city(CAT)
    paper.make(place.store, place.now)
    place.store.meta_set("paper_day", paper.date(place.now))
    assert papers(place.tick(8 * 3600)) == []


# ---- reading it

def test_the_last_paper_can_be_read_any_time():
    place = city(CAT)
    place.dm(CAT, "/paper")
    assert place.sent[-1].text == words.PAPER_NONE
    place.tick()
    place.dm(CAT, "/paper")
    assert "a story" in place.sent[-1].text and "delivery" in place.buttons(place.sent[-1])


def test_saying_no_changes_the_button_of_the_same_paper():
    place = city(CAT)
    place.tick()
    place.tap(CAT, "delivery", chat=CAT, message_id=5)
    last = place.sent[-1]
    assert isinstance(last, Edit) and words.BUTTON_DELIVERY[False] in [b.text for row in last.buttons for b in row]


def test_the_page_shows_the_last_paper():
    place = city(CAT)
    assert picture(place.app, place.player(CAT))["paper"] is None
    place.tick()
    shown = picture(place.app, place.player(CAT))["paper"]
    assert shown["number"] == 1 and "a story" in shown["head"]
