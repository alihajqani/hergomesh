import asyncio
import random

import pytest

from fakes import Dice, FakeReferee
from hergomesh.bot import texts as words
from hergomesh.bot.controller import App, Edit, Send
from hergomesh.bot.messages import Roll
from hergomesh.game.rules import fa
from hergomesh.store import Store

GROUP = -100
DAY = 86400


class Town:
    """An App with a fake clock and a list of everything it sends."""

    def __init__(self, store=None, start=100_000.0, **options):
        self.store = store or Store(":memory:")
        self.now = start
        self.sent = []
        self.rolled = []
        self.referee = FakeReferee()
        self.app = App(self.store, self.referee, self.out, "testbot", rng=Dice(),
                       clock=lambda: self.now, pause=self.no_pause, **options)
        self.app.names = random.Random(7)

    async def no_pause(self, seconds):
        pass

    async def out(self, message):
        """A die shows what the game's fake dice say, as if Telegram had rolled it. Dice go to
        `rolled` as (chat, how many messages came before), so that `sent` holds only texts."""
        if isinstance(message, Roll):
            self.rolled.append((message.chat_id, len(self.sent)))
            return 1 + self.app.rng.randrange(6)
        self.sent.append(message)
        return len(self.sent)

    def run(self, coroutine):
        return asyncio.run(coroutine)

    def group(self, tg_id, text, chat=GROUP, is_admin=False):
        self.run(self.app.group_message(chat, tg_id, text, is_admin))

    def dm(self, tg_id, text):
        self.run(self.app.private_message(tg_id, text))

    def tap(self, tg_id, data, chat=GROUP, message_id=None):
        async def answer():
            popup = await self.app.callback(chat, tg_id, data, message_id)
            if popup.after:
                await popup.after
            return popup

        popup = self.run(answer())
        assert len(popup.text) <= 200
        return popup.text

    def job(self, tg_id, level=1):
        """Play a ready job: one roll, told by the referee."""
        self.tap(tg_id, f"job:{level}:0", chat=tg_id)

    def tick(self, after=0):
        self.now += after
        before = len(self.sent)
        self.run(self.app.tick())
        return self.sent[before:]

    def player(self, tg_id):
        return self.store.player_by_tg(tg_id)

    def buttons(self, message):
        return [button.data for row in message.buttons for button in row if button.data]

    def heist(self, chat=GROUP):
        """Start a heist and return its event id."""
        self.group(10, "/heist", chat)
        return int(self.buttons(self.sent[-1])[0].split(":")[1])


def texts(messages):
    return "\n".join(message.text for message in messages)


def test_first_tap_creates_a_guest_and_the_popup_gives_the_nickname():
    town = Town()
    event = town.heist()
    popup = town.tap(11, f"join:{event}:driver")
    player = town.player(11)
    assert player["nickname"] in popup and player["neighborhood_id"] != 1 and player["dm"] == 0
    assert player["nickname"] not in town.tap(11, f"join:{event}:hacker")


def test_full_heist_from_taps_to_verdict():
    town = Town()
    event = town.heist()
    for tg_id, role in ((11, "driver"), (12, "hacker"), (13, "lookout")):
        town.tap(tg_id, f"join:{event}:{role}")
    choice = town.tick(180)
    assert f"choice:{event}:betray" in town.buttons(choice[-1])
    town.tap(12, f"choice:{event}:betray")
    result = town.tick(60)
    traitor = town.player(12)
    assert words.TRIAL_BETRAYAL in texts(result) and traitor["coins"] == 500
    court = result[-1]
    assert traitor["nickname"] not in "".join(m.text for m in result[:-1])
    assert f"vote:{event + 1}:{traitor['id']}" in town.buttons(court)
    for tg_id in (11, 13):
        town.tap(tg_id, f"vote:{event + 1}:{traitor['id']}")
    verdict = town.tick(300)
    assert traitor["nickname"] in texts(verdict) and town.player(12)["jail_until"] > town.now


def test_a_restart_finishes_an_open_heist():
    town = Town()
    event = town.heist()
    for tg_id in (11, 12, 13):
        town.tap(tg_id, f"join:{event}:driver")
    again = Town(store=town.store, start=town.now)
    assert again.tick(180) and again.tick(60)[-1].chat_id == GROUP
    assert town.store.event(event)["state"] == "done"


def test_small_crew_is_cancelled():
    town = Town()
    event = town.heist()
    town.tap(11, f"join:{event}:driver")
    assert words.HEIST_CANCELLED in texts(town.tick(180))
    assert town.player(11)["energy"] == 10


def test_a_private_plan_shows_its_odds_above_two_dice_and_the_result_below():
    town = Town()
    town.job(20)
    waiting, rolling, result = town.sent
    assert isinstance(waiting, Send) and isinstance(rolling, Edit) and rolling.message_id == 1
    assert fa(5) in rolling.text and town.rolled == [(20, 2), (20, 2)]
    assert isinstance(result, Send) and words.sum_line((4, 5)) in result.text
    assert "It worked!" in result.text and town.buttons(result) == ["jobs"]  # no group to share in


def test_refused_plan_explains_why():
    town = Town()
    town.dm(20, "/plan #Nobody")
    assert town.sent[-1].text == words.REFUSED["unknown_target"]


def test_plan_in_a_group_is_not_played():
    town = Town()
    town.group(5, "/plan I rob the bank")
    assert town.referee.plans == [] and town.player(5) is None
    assert town.sent[-1].buttons[0][0].url == "https://t.me/testbot?start=plan"


def test_commands_for_other_bots_and_chatter_are_ignored():
    town = Town()
    town.group(5, "/heist@otherbot")
    town.group(5, "hi everyone")
    town.group(5, "/weather")
    assert town.sent == []


def test_victim_gets_a_message_and_can_sue():
    town = Town()
    town.group(30, "/top")
    town.tap(30, "city:999")  # the victim joins the neighborhood
    town.dm(30, "/start")
    town.now += DAY + 1
    victim = town.player(30)
    town.dm(20, f"/plan I rob #{victim['nickname']} tonight")
    town.tick(600)  # no answer
    notice = [m for m in town.sent if isinstance(m, Send) and m.chat_id == 30][-1]
    sue = [d for d in town.buttons(notice) if d.startswith("sue:")][0]
    town.tap(30, sue, chat=30)
    court = town.sent[-1]
    assert court.chat_id == GROUP and any(d.endswith(":1") for d in town.buttons(court))


def test_share_posts_to_the_group_and_three_reports_hide_it():
    town = Town()
    town.tap(20, "city:999")
    town.job(20)
    share = [d for d in town.buttons(town.sent[-1]) if d.startswith("share:")][0]
    town.tap(20, share, chat=20)
    post = town.sent[-1]
    assert post.chat_id == GROUP and "It worked!" in post.text
    report = town.buttons(post)[0]
    posted = len(town.sent)
    for tg_id in (41, 42, 43):
        town.tap(tg_id, report)
    assert isinstance(town.sent[-1], Edit)
    assert (town.sent[-1].chat_id, town.sent[-1].message_id) == (GROUP, posted)
    assert "It worked!" not in town.sent[-1].text


def test_bad_button_data_is_safe():
    town = Town()
    for data in ("x", "", "join:999:driver", "join:abc:driver", "vote:1:abc", "choice:5:betray",
                 "share:5", "sue:5", "report:5", "city:abc",
                 "join:99999999999999999999:driver"):
        assert town.tap(50, data)


def test_only_an_admin_changes_settings():
    town = Town()
    town.group(5, "/settings off")
    assert town.store.neighborhood_for_chat(GROUP)["events_on"] == 1
    town.group(5, "/settings off", is_admin=True)
    town.group(5, f"/settings {fa(60)}", is_admin=True)
    hood = town.store.neighborhood_for_chat(GROUP)
    assert (hood["events_on"], hood["event_gap"]) == (0, 3600)


def test_quiet_groups_get_no_new_events():
    town = Town()
    town.run(town.app.bot_added(GROUP))
    assert town.tick() == []
    town.group(10, "/top")
    assert any(town.buttons(m) for m in town.tick())  # someone is there: a heist opens
    town.tick(180)
    assert town.tick(3600) == []  # nobody joined it, so no more


def test_edits_are_throttled():
    town = Town()
    event = town.heist()
    before = len(town.sent)
    for tg_id in (11, 12, 13):
        town.tap(tg_id, f"join:{event}:driver")
        town.tick()
    assert len(town.sent) - before == 1
    (edit,) = town.tick(10)
    assert all(town.player(t)["nickname"] in edit.text for t in (11, 12, 13))


def test_city_event_needs_two_active_neighborhoods():
    town = Town()
    town.group(10, "/settings off", is_admin=True)
    town.group(10, "/top", chat=-200)
    town.store.run("UPDATE neighborhoods SET events_on=1, last_event_at=?", town.now)
    town.store.run("UPDATE neighborhoods SET last_event_at=? WHERE chat_id=?", town.now, GROUP)
    town.group(10, "/top")
    posts = town.tick(1)
    assert sorted(m.chat_id for m in posts) == [-200, GROUP]
    data = town.buttons(posts[0])[0]
    town.tap(11, data, chat=posts[0].chat_id)
    end = town.tick(300)
    assert town.player(11)["coins"] == 3500 and fa(3000) in texts(end)
    assert town.tick(60) == []


def test_newspaper_goes_out_once_a_day():
    town = Town(start=10 * DAY, news_channel_id=-900)
    town.job(20)
    assert town.tick() == []  # before 17:30 UTC
    paper = town.tick(18 * 3600)
    assert [m.chat_id for m in paper] == [-900] and paper[0].text.startswith("📰")
    assert town.tick(60) == []


def test_bounty_bail_me_top_and_nick_commands():
    town = Town()
    town.dm(1, "/start")
    town.dm(2, "/start")
    town.dm(2, "/nick Old Fox")
    assert town.player(2)["nickname"] == "Old Fox"
    town.dm(1, "/nick Old Fox")
    assert town.player(1)["nickname"] != "Old Fox"
    town.dm(1, f"/bounty Old Fox {fa(200)}")
    assert town.player(1)["coins"] == 300 and fa(180) in town.sent[-1].text
    town.store.run("UPDATE players SET jail_until=? WHERE tg_id=2", town.now + 600)
    town.dm(1, "/bail Old Fox")
    assert town.player(2)["jail_until"] == 0
    town.dm(2, "/me")
    assert "Old Fox" in town.sent[-1].text
    town.dm(2, "/top")
    assert "Old Fox" in town.sent[-1].text


def test_owner_can_ban():
    town = Town(owner_id=1)
    town.dm(2, "/nick Villain")
    town.dm(3, "/ban Villain")
    assert town.player(2)["banned"] == 0
    town.dm(1, "/ban Villain")
    assert town.player(2)["banned"] == 1


def test_a_banned_player_can_do_nothing():
    town = Town(owner_id=1)
    town.dm(2, "/nick Villain")
    town.dm(1, "/ban Villain")
    town.dm(2, "/bounty Cat 200")
    assert town.sent[-1].text == words.REFUSED["banned"]
    assert town.tap(2, "city:1") == words.REFUSED["banned"]


@pytest.mark.parametrize("dice", [Dice(), Dice(1)])  # a success with a traitor, and a failure
def test_a_huge_crew_stays_within_telegram_limits(dice):
    town = Town()
    town.app.rng = dice
    event = town.heist()
    for tg_id in range(100, 250):
        town.tap(tg_id, f"join:{event}:driver")
    town.tick(180)
    town.tap(100, f"choice:{event}:betray")
    town.tick(60)
    for message in town.sent:
        assert len(message.text) <= 4096
        assert sum(len(row) for row in message.buttons) <= 100


def test_a_group_that_removes_the_bot_gets_no_more_messages():
    town = Town()
    town.group(10, "/top")
    town.app.bot_removed(GROUP)
    assert town.tick() == []
    town.run(town.app.bot_added(GROUP))
    assert town.store.neighborhood_for_chat(GROUP)["events_on"] == 1


class SlowStory(FakeReferee):
    """A model whose first story does not arrive until the test releases it."""

    def __init__(self):
        super().__init__()
        self.release = None
        self.calls = 0

    async def narrate(self, task, facts):
        self.calls += 1
        if self.calls == 1:
            await self.release.wait()
        return None


def two_heists(town):
    """One heist in each of two groups, both with a full crew."""
    events = []
    for chat, first in ((-100, 10), (-200, 20)):
        events.append(town.heist(chat))
        for tg_id in range(first, first + 3):
            town.tap(tg_id, f"join:{events[-1]}:driver", chat)
    return events


def slow_telegram(town):
    """Make sending give other work a turn, as a network call does."""
    async def out(message):
        await asyncio.sleep(0)
        return await town.out(message)
    town.app.out = out


async def two_ticks(town):
    await asyncio.gather(town.app.tick(), town.app.tick())


def test_a_slow_story_does_not_hold_back_the_next_heist():
    town = Town()
    two_heists(town)
    town.tick(181)
    town.now += 61
    town.app.referee = referee = SlowStory()
    before = len(town.sent)

    async def scenario():
        referee.release = asyncio.Event()
        tick = asyncio.create_task(town.app.tick())
        await asyncio.sleep(0.05)
        meanwhile = [m.chat_id for m in town.sent[before:] if isinstance(m, Send)]
        referee.release.set()
        await tick
        return meanwhile

    assert -200 in town.run(scenario())


def test_two_ticks_at_once_do_not_skip_the_secret_choice():
    town = Town()
    events = two_heists(town)
    slow_telegram(town)
    town.now += 181
    town.run(two_ticks(town))
    assert [town.store.event(e)["state"] for e in events] == ["choice", "choice"]


def test_two_ticks_at_once_settle_each_heist_once(caplog):
    town = Town()
    two_heists(town)
    town.tick(181)
    town.now += 61
    slow_telegram(town)
    before = len(town.sent)
    town.run(two_ticks(town))
    results = [m.chat_id for m in town.sent[before:] if isinstance(m, Send)]
    assert sorted(results) == [-200, -100]
    assert not [r for r in caplog.records if r.levelname == "ERROR"]


class OneName:
    """A random source that keeps drawing the same nickname."""

    def choice(self, items):
        return items[0]

    def randrange(self, *args):
        return args[0] if len(args) == 2 else 0


def test_a_full_name_pool_never_puts_the_telegram_id_in_a_nickname():
    town = Town()
    town.app.names = OneName()
    town.dm(987654321, "/start")
    town.dm(987654322, "/nick " + words.NUMBERED_NICKNAME.format(fa(3)))
    town.dm(987654323, "/start")
    names = [town.player(t)["nickname"] for t in (987654321, 987654322, 987654323)]
    assert len(set(names)) == 3
    assert not any(fa(9876) in name or "9876" in name for name in names)


def test_the_first_report_of_a_story_tells_the_owner_how_to_act():
    town = Town(owner_id=1)
    town.group(10, "/top")
    town.tap(20, "city:999")  # joins the group
    town.job(20)
    share = [d for d in town.buttons(town.sent[-1]) if d.startswith("share:")][0]
    action_id = int(share.split(":")[1])
    before = len(town.sent)
    town.tap(30, f"report:{action_id}")
    town.tap(31, f"report:{action_id}")
    notices = [m for m in town.sent[before:] if m.chat_id == 1]
    assert len(notices) == 1
    assert f"/hide {action_id}" in notices[0].text and "It worked!" in notices[0].text
    assert f"/ban #{action_id}" in notices[0].text
    assert town.player(20)["nickname"] in notices[0].text


def test_a_known_traitor_is_named_as_one_in_the_team_and_the_top_list():
    town = Town()
    town.dm(11, "/start")
    town.store.run("UPDATE players SET betrayals=2 WHERE tg_id=11")
    event = town.heist()
    town.tap(11, f"join:{event}:driver")
    assert words.TITLES["traitor"] in town.tick()[0].text
    town.group(10, "/top")
    assert words.TITLES["traitor"] in town.sent[-1].text


def test_the_owner_sees_who_played_and_who_came_back():
    town = Town(owner_id=1, start=10 * DAY)
    event = town.heist()
    for tg_id in (11, 12):
        town.tap(tg_id, f"join:{event}:driver")
    town.dm(13, "/start")  # looking is not playing
    town.now += DAY
    town.tap(11, "city:999")
    town.now += DAY
    town.dm(1, "/stats")
    assert town.sent[-1].text == words.stats({
        "players": 2, "today": 0, "week": 2, "next_day": (50, 2), "next_week": None, "dares": {"cards": 0, "finished": 0, "people": 0, "rate": None}, "answered": None, "daily": None, "invited": 0,
        "neighborhoods": 1, "removed": 0, "crew": 2, "layers": [], "reports": 0,
        "crew_jobs": {"free": 0, "look": 0, "used": None},
        "jobs": (0, 0), "again": None})
    town.dm(11, "/stats")
    assert town.sent[-1].text == words.HELP


def test_a_report_on_a_heist_does_not_offer_to_ban_one_member():
    town = Town(owner_id=1)
    event = town.heist()
    for tg_id in (11, 12, 13):
        town.tap(tg_id, f"join:{event}:driver")
    town.tick(180)
    result = town.tick(60)
    report = [d for m in result for d in town.buttons(m) if d.startswith("report:")][0]
    town.tap(30, report)
    notice = town.sent[-1]
    assert notice.chat_id == 1 and "/hide " in notice.text and "/ban" not in notice.text


def shared_story(town, tg_id=20, level=1):
    """A job of this player, shown in the group. Returns its id and the group's message id."""
    town.tap(tg_id, "city:999")  # joins the group
    town.job(tg_id, level)
    share = [d for m in town.sent for d in town.buttons(m) if d.startswith("share:")][-1]
    town.tap(tg_id, share, chat=tg_id)
    return int(share.split(":")[1]), len(town.sent)


def attacked(town, difficulty_dice=()):
    """Player 20 attacks player 30. Returns the private notice that player 30 gets."""
    town.group(30, "/top")
    town.tap(30, "city:999")
    town.dm(30, "/start")
    town.now += DAY + 1
    town.app.rng = Dice(*difficulty_dice)
    town.dm(20, f"/plan I rob #{town.player(30)['nickname']} tonight")
    town.tick(600)  # no answer
    return [m for m in town.sent if isinstance(m, Send) and m.chat_id == 30][-1]


def last_text(town, chat_id, message_id):
    """What this message says now."""
    edits = [m for m in town.sent if isinstance(m, Edit)
             and (m.chat_id, m.message_id) == (chat_id, message_id)]
    return (edits or [town.sent[message_id - 1]])[-1].text


def test_a_ban_from_a_report_hits_the_author_even_after_a_new_nickname():
    town = Town(owner_id=1)
    town.dm(20, "/nick Villain")
    action_id, _ = shared_story(town)
    town.tap(31, f"report:{action_id}")
    town.dm(20, "/nick Saint")
    town.dm(21, "/nick Villain")
    command = [line for line in town.sent[-1 - 2].text.splitlines() if line.startswith("/ban")]
    town.dm(1, command[0] if command else f"/ban #{action_id}")
    assert (town.player(20)["banned"], town.player(21)["banned"]) == (1, 0)
    town.dm(1, "/ban #999")
    assert town.sent[-1].text == words.OWNER_UNKNOWN


@pytest.mark.parametrize("command", ["/hide {}", "/ban #{}"])
def test_the_owner_takes_a_story_out_of_the_group(command):
    town = Town(owner_id=1, news_channel_id=-900)
    town.app.rng = Dice(5, 4)
    action_id, shared = shared_story(town, level=5)  # 1200 coins: also goes to the news channel
    news_post = [i for i, m in enumerate(town.sent, 1) if m.chat_id == -900][0]
    town.dm(1, command.format(action_id))
    assert "It worked!" not in last_text(town, GROUP, shared)
    assert "It worked!" not in last_text(town, -900, news_post)


def test_a_hidden_story_can_be_sued_for_but_is_not_shown_again():
    town = Town(owner_id=1)
    notice = attacked(town)
    sue = [d for d in town.buttons(notice) if d.startswith("sue:")][0]
    town.dm(1, "/hide " + sue.split(":")[1])
    town.tap(30, sue, chat=30)
    court = town.sent[-1]
    assert court.chat_id == GROUP and "It worked!" not in court.text
    assert any(d.endswith(":1") for d in town.buttons(court))


def test_hiding_a_story_under_trial_keeps_the_vote():
    town = Town(owner_id=1)
    notice = attacked(town)
    sue = [d for d in town.buttons(notice) if d.startswith("sue:")][0]
    action_id = sue.split(":")[1]
    town.tap(30, sue, chat=30)
    court = town.sent[-1]
    assert "It worked!" in court.text and f"report:{action_id}" in town.buttons(court)
    message_id = len(town.sent)
    town.dm(1, f"/hide {action_id}")
    edit = [m for m in town.sent if isinstance(m, Edit) and m.message_id == message_id][-1]
    assert "It worked!" not in edit.text and any(d.startswith("vote:") for d in town.buttons(edit))
    town.tick(300)
    closed = [m for m in town.sent if isinstance(m, Edit) and m.message_id == message_id][-1]
    assert closed.buttons == ()


def test_nobody_can_see_the_traitor_in_the_top_list_during_the_trial():
    town = Town()
    event = town.heist()
    for tg_id in (11, 12, 13):
        town.tap(tg_id, f"join:{event}:driver")
    town.store.run("UPDATE players SET betrayals=1")
    town.tick(180)
    town.tap(12, f"choice:{event}:betray")
    town.tick(60)
    town.group(10, "/top")
    assert fa(1100) not in town.sent[-1].text and words.TITLES["traitor"] not in town.sent[-1].text
    town.tick(300)
    town.group(10, "/top")
    assert fa(1100) in town.sent[-1].text and words.TITLES["traitor"] in town.sent[-1].text


@pytest.mark.parametrize("dice", [(3, 4), (0, 1, 99)])  # the attack works, or fails
def test_the_victim_can_report_the_story(dice):
    town = Town(owner_id=1)
    notice = attacked(town, dice)
    report = [d for d in town.buttons(notice) if d.startswith("report:")]
    assert len(report) == 1
    town.tap(30, report[0], chat=30)
    assert town.sent[-1].chat_id == 1 and "/hide" in town.sent[-1].text


def test_a_tap_in_the_news_channel_does_not_make_it_a_neighborhood():
    town = Town(owner_id=1, news_channel_id=-900)
    town.app.rng = Dice(5, 4)
    town.job(20, level=5)
    post = [m for m in town.sent if m.chat_id == -900][0]
    [report] = town.buttons(post)
    town.tap(30, report, chat=-900)
    assert town.store.one("SELECT 1 FROM neighborhoods WHERE chat_id=-900") is None
    assert town.store.one("SELECT COUNT(*) FROM reports")[0] == 1


def finished_heist(town, traitor=True):
    """A heist whose choices are over, so that the next tick settles it."""
    event = town.heist()
    for tg_id in (11, 12, 13):
        town.tap(tg_id, f"join:{event}:driver")
    town.tick(180)
    if traitor:
        town.tap(12, f"choice:{event}:betray")
    town.now += 60
    return event


def test_the_result_and_the_court_do_not_wait_for_the_story():
    town = Town()
    finished_heist(town)
    town.app.referee = referee = SlowStory()
    before = len(town.sent)

    async def stopped_in_the_middle():
        referee.release = asyncio.Event()
        tick = asyncio.create_task(town.app.tick())
        await asyncio.sleep(0.05)
        tick.cancel()
        await asyncio.gather(tick, return_exceptions=True)

    town.run(stopped_in_the_middle())
    sends = [m for m in town.sent[before:] if isinstance(m, Send)]
    assert sends[0].text == town.store.one("SELECT story FROM actions")["story"]
    assert any(d.startswith("vote:") for d in town.buttons(sends[1]))


def test_the_story_is_added_to_the_result_unless_it_was_hidden():
    for hidden in (False, True):
        town = Town()
        finished_heist(town, traitor=False)
        town.referee.story = "The narrator speaks"
        if hidden:
            narrate = town.referee.narrate

            async def hide_first(task, facts):
                town.store.run("UPDATE actions SET hidden=1")
                return await narrate(task, facts)
            town.referee.narrate = hide_first
        town.run(town.app.tick())
        told = [m for m in town.sent if "The narrator speaks" in m.text]
        assert len(told) == (0 if hidden else 1)
        if not hidden:
            assert isinstance(told[0], Edit) and not told[0].text.startswith("The narrator")
            assert "The narrator" in town.store.one("SELECT story FROM actions")["story"]


def test_a_tap_does_not_wait_for_the_group_message():
    town = Town()
    event = town.heist()
    before = len(town.sent)
    town.tap(11, f"join:{event}:driver")
    assert len(town.sent) == before
    assert town.player(11)["nickname"] in town.tick()[0].text


def test_a_plan_cut_off_by_a_restart_is_explained():
    town = Town()
    town.dm(20, "/start")
    town.store.run("UPDATE players SET energy=8, energy_at=?", town.now)
    town.store.run("INSERT INTO open_plans(player_id, message_id) VALUES(?, 5)", town.player(20)["id"])
    again = Town(store=town.store, start=town.now)
    again.run(again.app.recover())
    [edit] = again.sent
    assert isinstance(edit, Edit) and (edit.chat_id, edit.message_id) == (20, 5)
    assert again.player(20)["energy"] == 10


def test_the_waiting_message_of_an_open_plan_is_remembered():
    town = Town()
    kept = []
    town.referee.during = lambda: kept.append(
        town.store.one("SELECT message_id FROM open_plans")["message_id"])
    town.job(20)
    assert kept == [1] and town.store.one("SELECT * FROM open_plans") is None


def city(town, chats):
    """Make these groups active and due for a city event, with no heist due."""
    for chat in chats:
        town.group(10, "/top", chat=chat)
    town.store.run("UPDATE neighborhoods SET last_event_at=?", town.now)


def test_one_slow_group_does_not_hold_back_the_city_event():
    town = Town()
    chats = (-100, -200, -300)
    city(town, chats)
    before = len(town.sent)

    async def scenario():
        flood = asyncio.Event()

        async def out(message):
            if message.chat_id == -100 and isinstance(message, Send):
                await flood.wait()
            return await town.out(message)

        town.app.out = out
        tick = asyncio.create_task(town.app.tick())
        await asyncio.sleep(0.05)
        reached = [m.chat_id for m in town.sent[before:]]
        saved = [chat for chat, _ in town.store.event_data(1)["messages"]]
        town.now += 301
        await town.app.tick()  # the event ends before the slow group gets it
        flood.set()
        await tick
        return reached, saved

    reached, saved = town.run(scenario())
    assert sorted(reached) == sorted(saved) == [-300, -200]
    late = [m for m in town.sent if m.chat_id == -100][-1]
    assert isinstance(late, Edit) and late.buttons == ()  # no join buttons stay behind


def test_a_heist_opened_after_a_slow_story_has_its_full_time():
    town = Town()
    finished_heist(town, traitor=False)
    town.group(10, "/top", chat=-200)
    town.store.run("UPDATE neighborhoods SET active_at=0 WHERE chat_id=-200")

    class Late(FakeReferee):
        async def narrate(self, task, facts):
            town.now += 100
            town.store.run("UPDATE neighborhoods SET active_at=? WHERE chat_id=-200", town.now)

    town.app.referee = Late()
    town.run(town.app.tick())
    opened = town.store.one("SELECT ends_at FROM events WHERE state='join' AND kind='heist'")
    assert opened["ends_at"] == town.now + 180


def failing_group(town):
    """Nothing reaches the group any more."""
    async def out(message):
        return None if message.chat_id == GROUP else await town.out(message)
    town.app.out = out


def test_a_share_that_fails_says_so_and_can_be_repeated():
    town = Town()
    town.tap(20, "city:999")
    town.job(20)
    share = [d for d in town.buttons(town.sent[-1]) if d.startswith("share:")][0]
    working = town.app.out
    failing_group(town)
    assert town.tap(20, share, chat=20) == words.SEND_FAILED
    town.app.out = working
    assert town.tap(20, share, chat=20) == words.SHARED


def test_a_lawsuit_that_does_not_reach_the_group_can_be_repeated():
    town = Town()
    notice = attacked(town)
    sue = [d for d in town.buttons(notice) if d.startswith("sue:")][0]
    working = town.app.out
    failing_group(town)
    assert town.tap(30, sue, chat=30) == words.SEND_FAILED
    assert town.store.one("SELECT 1 FROM events WHERE kind='trial'") is None
    town.app.out = working
    assert town.tap(30, sue, chat=30) == words.SUED


def test_a_newcomer_from_the_group_button_gets_a_quick_start_first():
    town = Town()
    event = town.heist()
    town.tap(11, f"join:{event}:driver")
    town.dm(11, "/start plan")
    rules, story = town.sent[-2:]
    assert rules.text == words.arrival(town.player(11)["nickname"])
    assert len(rules.text) < 250 and "/help" in rules.text and story.text == words.OPENING
    town.tap(11, "open:run", chat=11)
    town.tap(11, next(d for d in town.buttons(town.sent[-1]) if d.startswith("scene:")), chat=11)
    town.tap(11, "drop", chat=11)
    before = len(town.sent)
    town.dm(11, "/start plan")
    [jobs] = town.sent[before:]
    assert any(d.startswith("job:") for d in town.buttons(jobs))


def test_repeated_commands_do_not_flood_the_group():
    town = Town()
    for _ in range(20):
        for command in ("/top", "/start", "/plan", "/settings", "/here"):
            town.group(5, command)
    assert len(town.sent) == 5
    town.now += 31
    town.group(5, "/top")
    assert len(town.sent) == 6
    town.group(5, "/top", chat=-200)
    assert len(town.sent) == 7


def test_the_cooldown_never_blocks_a_heist_or_an_admin():
    town = Town()
    town.store.neighborhood_for_chat(GROUP)
    town.store.run("UPDATE neighborhoods SET last_event_at=?", town.now - 290)
    for _ in range(3):
        town.group(5, "/heist")
    assert len(town.sent) == 1  # one "not now"
    town.now += 10
    assert town.heist()
    for value in ("off", "on", "60"):
        town.group(5, f"/settings {value}", is_admin=True)
    hood = town.store.neighborhood_for_chat(GROUP)
    assert (hood["events_on"], hood["event_gap"]) == (1, 3600)


def test_an_open_heist_moves_with_an_upgraded_group():
    town = Town()
    event = town.heist()
    for tg_id in (11, 12, 13):
        town.tap(tg_id, f"join:{event}:driver")
    town.run(town.app.chat_moved(GROUP, -1009))
    again = town.sent[-1]
    assert again.chat_id == -1009 and f"join:{event}:driver" in town.buttons(again)
    choice = [m for m in town.tick(180) if f"choice:{event}:betray" in town.buttons(m)]
    assert [m.chat_id for m in choice] == [-1009]


def test_open_trials_and_city_events_move_with_an_upgraded_group():
    town = Town()
    finished_heist(town)
    town.run(town.app.tick())
    city(town, (GROUP, -200))
    town.tick()
    before = len(town.sent)
    town.run(town.app.chat_moved(GROUP, -1009))
    moved = [d.split(":")[0] for m in town.sent[before:] for d in town.buttons(m)]
    assert {m.chat_id for m in town.sent[before:]} == {-1009}
    assert "vote" in moved and "city" in moved
    data = town.store.event_data(town.store.one("SELECT id FROM events WHERE kind='city'")["id"])
    assert sorted(chat for chat, _ in data["messages"]) == [-1009, -200]


@pytest.mark.parametrize("text", ["سلام", "سلام!", "چیکار باید بکنم؟", "چی‌کار کنم", "نمی‌دونم چی بنویسم"])
def test_a_lost_newcomer_gets_the_rules_and_the_story_at_once_without_the_model(text):
    town = Town()
    town.dm(1, text)
    nickname = town.store.player_by_tg(1)["nickname"]
    assert [m.text for m in town.sent] == [words.arrival(nickname), words.OPENING]
    assert town.sent[1].buttons and town.referee.asked == []
    town.tap(1, "open:run", chat=1)
    before = len(town.sent)
    town.dm(1, text)
    assert town.sent[before].text == words.HELP and town.referee.asked == []


def test_a_victim_without_a_neighborhood_is_not_offered_the_court():
    town = Town()
    town.dm(1, "/start")
    town.dm(2, "/start")
    town.now += 2 * DAY
    victim = town.store.player_by_tg(2)["id"]
    town.tap(1, f"rob:{victim}", chat=1)
    notice = next(m for m in town.sent if m.chat_id == 2 and "سراغت اومد" in m.text)
    assert "−" in notice.text  # the robbery worked
    assert not any(b.data.startswith("sue") for row in notice.buttons for b in row)


@pytest.mark.parametrize("url", ["", "https://game.example"])
def test_the_opening_in_the_chat_offers_the_intro_when_there_is_a_page(url, tmp_path):
    from hergomesh.journal import Journal
    town = Town()
    town.app.web_url = url
    town.app.journal = Journal(tmp_path)
    sent = []

    async def out(message):
        sent.append(message)
        return len(sent)
    town.app.out = out
    asyncio.run(town.app.private_message(20, "/start"))
    [opening_message] = [m for m in sent if m.text == words.OPENING]
    first = opening_message.buttons[0][0]
    assert (first.text == words.BUTTON_INTRO and first.page == url) == bool(url)
    assert len(opening_message.buttons) == len(words.OPENING_BUTTONS) + bool(url)
    offered = [e for e in town.app.journal.read(0, 2e10) if e["kind"] == "intro"]
    assert [e["text"] for e in offered] == (["offered"] if url else [])
