"""Who did it? A masked robbery, three clues, four suspects, and a neighborhood that has to talk."""

import asyncio

import pytest

from fakes import Dice
from hergomesh import news, paper
from hergomesh.bot import texts as words
from hergomesh.game import operations as ops, seeds, whodunit
from hergomesh.store import CENTER_ID
from hergomesh.web.state import picture
from test_controller import GROUP, Town
from test_operations import BANK, DAY, NOW, ready, refused, scene_id

THIEF, CREW = 20, (21, 22, 23, 24, 25)
STORY = "Cat emptied the safe"


def town_of(*tg_ids, chat=GROUP, **options):
    """Players of one group who were here today, all of them reachable in private."""
    town = Town(start=NOW, **options)
    for tg_id in tg_ids:
        town.dm(tg_id, "/start")
        if chat:
            town.group(tg_id, "/here", chat)
        town.store.run("INSERT OR IGNORE INTO seen(player_id, day) VALUES(?,?)", town.player(tg_id)["id"], int(NOW // DAY))
    town.store.run("UPDATE players SET coins=5000")
    town.sent.clear()
    return town


def rob(town, tg_id=THIEF, title=BANK, dice=None):
    """Win a job without a chase. Returns the result."""
    store, me = town.store, town.player(tg_id)["id"]
    store.run("UPDATE players SET energy=10 WHERE id=?", me)
    store.run("DELETE FROM places")  # the bank would be harder the second time
    ops.start(store, me, scene_id(store, title), town.now)
    return ops.go(store, me, ready(store, me), None, (STORY, "lost"), 1, town.now, dice or Dice())


def robbed(*crew, **options):
    town = town_of(THIEF, *(crew or CREW), **options)
    result = rob(town)
    return town, result.case, result


def data(town, case):
    return town.store.event_data(case)


def index(town, case, tg_id=THIEF):
    return data(town, case)["suspects"].index(town.player(tg_id)["id"])


def innocent(town, case):
    """(tg id, place in the list) of the suspects who did not do it."""
    thief = town.player(THIEF)["id"]
    return [(town.store.player(p)["tg_id"], i) for i, p in enumerate(data(town, case)["suspects"]) if p != thief]


def close(town):
    return town.tick(whodunit.OPEN_SECONDS)


# ---- when a case is opened

def test_a_clean_robbery_opens_a_case_with_four_suspects_and_three_clues():
    town, case, _ = robbed()
    event, found = town.store.event(case), data(town, case)
    assert (event["kind"], event["state"], event["ends_at"]) == ("case", "open", NOW + whodunit.OPEN_SECONDS)
    assert len(set(found["suspects"])) == 4 and town.player(THIEF)["id"] in found["suspects"]
    assert len({clue["clue"] for clue in found["clues"]}) == 3


def test_the_clues_fit_the_thief_and_free_everybody_else():
    for _ in range(30):
        town, case, _ = robbed()
        found, thief = data(town, case), index(town, case)
        assert all(found["fits"][thief])
        assert all(not all(fits) for i, fits in enumerate(found["fits"]) if i != thief)


def test_one_clue_comes_from_what_the_thief_really_used():
    town, case, _ = robbed()
    assert any(name in clue["clue"] for clue in data(town, case)["clues"]
               for name in ("لباس نگهبان", "سوسک پلاستیکی", "اسپری رنگ", "موتور"))


def test_too_few_people_means_no_case():
    town, case, _ = robbed(21, 22)
    assert case is None


def test_who_was_in_jail_has_an_alibi():
    town = town_of(THIEF, 21, 22, 23, 24)
    town.store.run("UPDATE players SET jail_until=? WHERE tg_id=21", NOW + 60)
    case = rob(town).case
    assert town.player(21)["id"] not in data(town, case)["suspects"]


def test_one_open_case_in_a_neighborhood_and_one_a_day_for_a_thief():
    town, case, _ = robbed()
    assert rob(town, 21).case is None  # one is open
    close(town)
    assert rob(town, THIEF, "بردن الماس آبی موزه").case is None  # the same thief, the same day
    assert rob(town, 22).case


def test_a_thief_who_was_caught_running_is_no_secret():
    town = town_of(THIEF, *CREW)
    me = town.player(THIEF)["id"]
    ops.start(town.store, me, scene_id(town.store), NOW)
    ops.go(town.store, me, ready(town.store, me, 4), None, (STORY, "lost"), 1, NOW, Dice(5, 5))
    job = ops.current(town.store, me, NOW)
    result = ops.flee(town.store, job.id, False, ("away", "caught"), 1, NOW, Dice(0, 0))
    assert result.caught and result.case is None


def test_a_group_that_wants_no_events_gets_no_case():
    town = town_of(THIEF, *CREW)
    town.store.run("UPDATE neighborhoods SET events_on=0")
    assert rob(town).case is None


# ---- the group plays

def test_the_group_gets_the_case_once_without_the_name_of_the_thief():
    town, case, _ = robbed()
    sent = [m for m in town.tick() if m.chat_id == GROUP and BANK in m.text]
    assert len(sent) == 1 and BANK in sent[0].text and STORY not in sent[0].text
    assert all(clue["clue"] in sent[0].text for clue in data(town, case)["clues"])
    assert f"ask:{case}:0" in town.buttons(sent[0]) and f"accuse:{case}:3" in town.buttons(sent[0])
    assert not [m for m in town.tick(5) if BANK in m.text]


def test_a_question_is_answered_truly_and_only_once():
    town, case, _ = robbed()
    town.tick()
    first = town.tap(24, f"ask:{case}:0")
    found = data(town, case)
    truths = [clue["yes" if fits else "no"] for clue, fits in zip(found["clues"], found["fits"][0])]
    assert any(truth in first for truth in truths)
    again = town.tap(24, f"ask:{case}:1")
    assert first.splitlines()[0] in again and first != again  # the same answer, not another one


def test_three_people_who_ask_about_one_suspect_hear_of_all_three_clues():
    town, case, _ = robbed()
    town.tick()
    thief = index(town, case)
    answers = [town.tap(tg_id, f"ask:{case}:{thief}") for tg_id in (31, 32, 33)]
    assert all(any(clue["yes"] in answer for answer in answers) for clue in data(town, case)["clues"])


def test_everybody_accuses_once_and_nobody_themselves():
    town, case, _ = robbed()
    town.tick()
    tg_id, own = innocent(town, case)[0]
    assert words.REFUSED["case_self"] in town.tap(tg_id, f"accuse:{case}:{own}")
    thief = index(town, case)
    town.tap(tg_id, f"accuse:{case}:{thief}")
    assert words.REFUSED["case_accused"] in town.tap(tg_id, f"accuse:{case}:{thief}")
    assert town.store.one("SELECT COUNT(*) FROM votes WHERE event_id=?", case)[0] == 1


@pytest.mark.parametrize("name", ["ask", "accuse"])
@pytest.mark.parametrize("place", [-1, 4, 99])
def test_a_suspect_who_does_not_exist_is_refused(name, place):
    town, case, _ = robbed()
    assert words.REFUSED["case_closed"] in town.tap(24, f"{name}:{case}:{place}")
    assert words.REFUSED["case_closed"] in town.tap(24, f"{name}:{case + 9}:0")


def test_another_neighborhood_cannot_accuse_from_the_page():
    town, case, _ = robbed()
    assert words.REFUSED["case_foreign"] in town.tap(77, f"accuse:{case}:0", chat=77)


def test_the_message_counts_the_accusations():
    town, case, _ = robbed()
    town.tick()
    town.tap(31, f"accuse:{case}:{index(town, case)}")
    edits = [m for m in town.tick(15) if m.chat_id == GROUP]
    assert words.accused(1) in edits[-1].text


# ---- how it ends

def test_the_thief_is_named_and_pays_those_who_were_right():
    town, case, result = robbed()
    town.tick()
    thief, (_, other) = index(town, case), innocent(town, case)[0]
    for tg_id in (31, 32):
        town.tap(tg_id, f"accuse:{case}:{thief}")
    town.tap(33, f"accuse:{case}:{other}")
    before = {tg_id: town.player(tg_id)["coins"] for tg_id in (THIEF, 31, 32, 33)}
    sent = [m for m in close(town) if m.chat_id == GROUP]
    fine = result.delta * whodunit.FINE // 100
    assert town.player(THIEF)["coins"] == before[THIEF] - fine
    assert [town.player(t)["coins"] - before[t] for t in (31, 32, 33)] == [fine // 2, fine // 2, 0]
    assert town.player(THIEF)["nickname"] in sent[-1].text and STORY in sent[-1].text


def test_the_fine_never_takes_more_than_the_thief_has():
    town, case, _ = robbed()
    town.tap(31, f"accuse:{case}:{index(town, case)}")
    town.store.run("UPDATE players SET coins=10 WHERE tg_id=?", THIEF)
    before = town.player(31)["coins"]
    close(town)
    assert town.player(THIEF)["coins"] == 0 and town.player(31)["coins"] == before + 10


def test_an_innocent_who_is_blamed_gets_an_apology_and_the_thief_stays_secret():
    town, case, result = robbed()
    town.tick()
    tg_id, other = innocent(town, case)[0]
    town.tap(31, f"accuse:{case}:{other}")
    town.tap(32, f"accuse:{case}:{other}")
    coins, loot = town.player(tg_id)["coins"], town.player(THIEF)["coins"]
    sent = close(town)
    group = "\n".join(m.text for m in sent if m.chat_id == GROUP)
    assert town.player(tg_id)["coins"] == coins + whodunit.SORRY
    assert town.player(THIEF)["coins"] == loot + min(whodunit.GLORY_MAX, result.delta * whodunit.GLORY // 100)
    assert STORY not in group and town.player(THIEF)["nickname"] not in group.split("\n\n")[-1]
    assert f"own:{case}" in [d for m in sent if m.chat_id == THIEF for d in town.buttons(m)]


def test_a_tie_and_a_case_without_a_word_end_without_a_name():
    town, case, _ = robbed()
    town.tap(31, f"accuse:{case}:{index(town, case)}")
    town.tap(32, f"accuse:{case}:{innocent(town, case)[0][1]}")
    coins = town.player(THIEF)["coins"]
    text = "\n".join(m.text for m in close(town) if m.chat_id == GROUP)
    assert STORY not in text and town.player(THIEF)["coins"] == coins + whodunit.GLORY_MAX
    quiet, _, _ = robbed()
    coins = quiet.player(THIEF)["coins"]
    close(quiet)
    assert quiet.player(THIEF)["coins"] == coins  # nobody tried, so there is nothing to be proud of


def test_after_the_time_nobody_can_accuse():
    town, case, _ = robbed()
    town.now += whodunit.OPEN_SECONDS
    assert words.REFUSED["case_closed"] in town.tap(31, f"accuse:{case}:0")


def test_overlapping_ticks_end_it_once():
    town, case, _ = robbed()
    town.tap(31, f"accuse:{case}:{index(town, case)}")
    town.now += whodunit.OPEN_SECONDS
    before = town.player(31)["coins"]

    async def twice():
        await asyncio.gather(town.app.tick(), town.app.tick())
    town.run(twice())
    fines = town.player(31)["coins"] - before
    town.tick(5)
    assert town.player(31)["coins"] - before == fines > 0


def test_a_banned_thief_ends_the_case_without_coins():
    town, case, _ = robbed()
    town.tap(31, f"accuse:{case}:{index(town, case)}")
    news.ban(town.store, town.player(THIEF)["id"])
    coins = town.player(31)["coins"]
    text = "\n".join(m.text for m in close(town))
    assert town.player(31)["coins"] == coins and STORY not in text


def test_a_hidden_story_is_not_told_at_the_end():
    town, case, result = robbed()
    town.tap(31, f"accuse:{case}:{index(town, case)}")
    news.hide(town.store, result.action_id)
    assert STORY not in "\n".join(m.text for m in close(town))


# ---- the secret is kept everywhere

def test_the_page_the_channel_and_the_paper_do_not_tell():
    town = town_of(THIEF, *CREW, news_channel_id=-500)
    result = rob(town)
    town.run(town.app._after_plan(town.player(THIEF)["id"], result))
    assert not [m for m in town.sent if m.chat_id == -500]
    page = picture(town.app, town.player(24))
    assert STORY not in str(page["news"]) and all(row["who"] is None for row in page["news"])
    assert paper.make(town.store, town.now)
    asyncio.run(paper.narrate(town.store, town.referee, paper.today(town.now)))
    text = paper.text(town.store, paper.last(town.store))
    assert STORY not in text and BANK in text  # the case itself is news


def test_the_thief_cannot_share_the_story_while_the_case_is_open():
    town, case, result = robbed()
    assert words.REFUSED["case_open"] in town.tap(THIEF, f"share:{result.action_id}", chat=THIEF)
    _, buttons = town.app._result(town.player(THIEF)["id"], result, False)
    data_ = [b.data for row in buttons for b in row]
    assert f"share:{result.action_id}" not in data_ and "case" in data_


def test_when_it_is_solved_the_story_is_news_again():
    town, case, _ = robbed()
    town.tap(31, f"accuse:{case}:{index(town, case)}")
    close(town)
    assert STORY in str(picture(town.app, town.player(24))["news"])
    text = paper.text(town.store, paper.last(town.store))  # it came out just after the case
    assert STORY in text and town.player(THIEF)["nickname"] in text


def test_a_thief_who_got_away_may_boast_once():
    town, case, _ = robbed()
    close(town)
    assert STORY not in str(picture(town.app, town.player(24))["news"])
    assert words.REFUSED["case_not_you"] in town.tap(24, f"own:{case}", chat=24)
    town.sent.clear()
    town.tap(THIEF, f"own:{case}", chat=THIEF)
    assert STORY in "\n".join(m.text for m in town.sent if m.chat_id == GROUP)
    assert STORY in str(picture(town.app, town.player(24))["news"])
    assert words.REFUSED["already"] in town.tap(THIEF, f"own:{case}", chat=THIEF)


def test_nobody_owns_up_while_the_case_is_open():
    town, case, _ = robbed()
    assert words.REFUSED["case_open"] in town.tap(THIEF, f"own:{case}", chat=THIEF)


# ---- without a group, on the page and after trouble

def test_the_center_plays_in_private():
    town, case, _ = robbed(chat=None)
    assert town.store.event(case)["neighborhood_id"] == CENTER_ID
    town.dm(24, "/case")
    assert BANK in town.sent[-1].text and f"accuse:{case}:0" in town.buttons(town.sent[-1])
    town.tap(24, f"accuse:{case}:{index(town, case)}", chat=24)
    told = [m for m in close(town) if m.chat_id == 24]
    assert STORY in "\n".join(m.text for m in told)


def test_without_a_case_the_command_says_so():
    town = town_of(THIEF)
    town.dm(THIEF, "/case")
    assert town.sent[-1].text == words.CASE_NONE


def test_suspects_hear_of_it_once_and_the_others_are_left_alone():
    town, case, _ = robbed()
    town.dm(26, "/start")
    told = [m.chat_id for m in town.tick() if words.CASE_NAMED.split("{")[0] in m.text]
    assert sorted(told) == sorted(tg_id for tg_id, _ in innocent(town, case))
    assert not [m for m in town.tick(5) if words.CASE_NAMED.split("{")[0] in m.text]


def test_do_not_disturb_is_respected():
    town = town_of(THIEF, 21, 22, 23)
    for tg_id in (21, 22, 23):
        town.tap(tg_id, "quiet", chat=tg_id)
    rob(town)
    assert not [m for m in town.tick() if m.chat_id in (21, 22, 23)]


def test_the_page_shows_the_case_and_takes_the_buttons_away_after_the_accusation():
    town, case, _ = robbed()
    tg_id, _ = innocent(town, case)[0]
    event = picture(town.app, town.player(tg_id))["events"][0]
    assert event["kind"] == "case" and not event["voted"]
    town.tap(tg_id, f"accuse:{case}:{index(town, case)}", chat=tg_id)
    event = picture(town.app, town.player(tg_id))["events"][0]
    assert event["voted"] and "accuse:" not in str(event["buttons"]) and "ask:" in str(event["buttons"])


def test_a_case_that_did_not_arrive_is_posted_later():
    town, case, _ = robbed()
    out, town.app.out = town.app.out, None

    async def broken(message):
        return None
    town.app.out = broken
    town.tick()
    town.app.out = out
    assert not [m for m in town.tick(5) if BANK in m.text]  # not at once again
    assert [m for m in town.tick(60) if m.chat_id == GROUP and BANK in m.text]


def test_while_telegram_is_away_a_case_stays_open():
    class Link:
        down = True

        def outages(self):
            return []
    town = town_of(THIEF, *CREW, link=Link())
    case = rob(town).case
    close(town)
    assert town.store.event(case)["state"] == "open"
    town.app.link.down = False
    town.tick(60)
    assert town.store.event(case)["state"] == "done"


def test_the_case_follows_a_robbery_to_the_other_neighborhood():
    town = town_of(THIEF, *CREW)
    town.group(41, "/here", -200)
    store, me = town.store, town.player(THIEF)["id"]
    ops.start(store, me, scene_id(store), NOW)
    ops.relocate(store, me, town.player(41)["neighborhood_id"], NOW)
    case = ops.go(store, me, ready(store, me), None, (STORY, "lost"), 1, NOW, Dice()).case
    town.sent.clear()
    assert [m.chat_id for m in town.tick() if BANK in m.text and "ask:" in str(town.buttons(m))] == [-200]
    assert store.event(case)["neighborhood_id"] == town.player(41)["neighborhood_id"]


def test_all_answers_fit_in_a_popup():
    name = "ن" * 20
    clues = [whodunit.clue(kind, "یه وسیله با اسم خیلی بلند") for kind in seeds.CLUES] + [
        dict(zip(("clue", "yes", "no"), trace)) for trace in seeds.TRACES]
    for clue in clues:
        for fits in (True, False):
            assert len(words.testimony(name, 3, clue, fits, repeated=True)) <= 200
            newcomer = words.NEW_PLAYER.format(name)  # the first tap also brings a name
            assert len(f"{words.testimony(name, 3, clue, fits)}\n{newcomer}") <= 200
    assert len({clue["clue"] for clue in clues}) == len(clues)
