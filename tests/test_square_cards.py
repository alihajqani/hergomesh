"""The square as people see it: one word, one card, the taps and the clock."""

import asyncio
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from hergomesh import news
from hergomesh.bot import texts as words
from hergomesh.bot.messages import REFUSED, Doors, Post, Send
from hergomesh.game import dares, leave
from hergomesh.game.rules import fa
from hergomesh.journal import Journal
from test_dare_cards import BABAK, MINA, NAMES, NIMA, SARA, Street

DAY = 86400
SQUARE = -1007
MOVED = -1001234567890  # as long as a real one, so that the journal would hide it
EVENING = 20_005 * DAY + 64_200  # 21:20 in Tehran, a Wednesday
DARA = 15
NAMES[DARA] = "دارا"


class Plaza(Street):
    def __init__(self, **options):
        super().__init__(start=options.pop("start", EVENING), square_id=SQUARE, **options)
        self.refuse = lambda message: False  # which cards Telegram does not take
        self.lose = lambda message: False  # which cards get no answer, or "too fast"
        self.refuse_door = lambda: False

    async def out(self, message):
        if isinstance(message, Doors):
            await asyncio.sleep(0)
            if self.refuse_door():
                return None
        if not isinstance(message, Post):
            return await super().out(message)
        await asyncio.sleep(0)
        if self.lose(message):
            return None
        if self.refuse(message):
            return REFUSED if message.picture else None
        self.sent.append(message)
        return message.message_id or len(self.sent)

    def say(self, who, text):
        before = len(self.sent)
        self.run(self.app.square_text(who, NAMES[who], text))
        return self.sent[before:]

    def posts(self):
        return [m for m in self.sent if isinstance(m, Post)]

    def card(self):
        return self.posts()[-1]

    def data(self, act):
        [data] = [b.data for row in self.card().buttons for b in row if b.data and b.data.split(":")[2] == act]
        return data

    def row(self, number=None):
        return self.store.one("SELECT * FROM dares WHERE id=?", number or self.data_id())

    def data_id(self):
        return self.store.one("SELECT MAX(id) FROM dares")[0]

    def touch(self, who, data, message_id=77, pictured=False):
        async def answer():
            popup = await self.app.square_tap(who, NAMES[who], message_id, data, pictured)
            if popup.after:
                await popup.after
            return popup
        popup = self.run(answer())
        assert len(popup.text) <= 200
        return popup.text

    def push(self, who, act):
        return self.touch(who, self.data(act))

    def open(self, who, call="کُری", pick="p0"):
        self.say(who, call)
        self.push(who, pick)

    def right(self):
        return f"g{dares.WAYS.index(self.row()['real'])}"

    def wrong(self):
        return f"g{(dares.WAYS.index(self.row()['real']) + 1) % 3}"

    def pass_votes(self, dare_id, count):
        """This many new people vote, each after the last edit."""
        for _ in range(count):
            self.voters = getattr(self, "voters", 100) + 1
            NAMES[self.voters] = f"voter {self.voters}"
            self.now += 11
            self.touch(self.voters, f"s:{dare_id}:v1", message_id=self.row(dare_id)["message_id"])

    def labels(self):
        return [b.text for row in self.card().buttons for b in row]


# ---- a round

def test_a_round_from_the_word_to_the_result_is_one_message():
    place = Plaza()
    place.open(NIMA, "کُری ۲", "p4")
    place.push(SARA, place.right())
    place.tick(after=30)
    new, *edits = place.posts()
    assert new.message_id is None and len(edits) == 3 and {m.message_id for m in edits} == {1} and new.chat_id == SQUARE
    assert "سارا گرفتش" in edits[-1].text.replace("\u2068", "").replace("\u2069", "") and "۴ تا از نوچه‌های" in edits[-1].text
    assert place.labels() == [words.BUTTON_REVENGE, words.BUTTON_FLAG, words.BUTTON_CREW_WHY]


def test_the_empty_seat_says_who_wins_how_much():
    place = Plaza()
    place.open(NIMA, "کُری ۲", "p4")
    text = place.card().text
    assert "سر ۲ نوچه" in text and "جای تو" in text and "نیما" in text and "۲ تا نوچه می‌گیره" in text and "تو ۴ تا" in text
    assert any(line in text for line in words.DARE_LINES["roof"])


@pytest.mark.parametrize("pick", [f"p{n}" for n in range(6)])
def test_only_the_author_hears_the_way_before_the_end(pick):
    place = Plaza()
    place.say(NIMA, "کُری")
    everything = place.card()
    told = place.push(NIMA, pick)
    row = place.row()
    assert words.DARE_WAYS[row["real"]] in told and row["claim"] == dares.WAYS[int(pick[1]) // 2]
    assert (row["real"] == row["claim"]) is (int(pick[1]) % 2 == 0)
    assert len({len(b.text.split()) for line in everything.buttons for b in line}) == 1  # no label stands out
    others = place.push(BABAK, "v1") + place.push(SARA, "g0") + place.card().text
    assert "راستش رو گفته" not in others and "بلوف زده" not in others
    assert row["claim"] == row["real"] or f"از {words.DARE_WAYS[row['real']]} میا" not in place.card().text


def test_alone_there_is_a_result_after_90_seconds():
    place = Plaza()
    place.open(NIMA, "کُری ۳")
    assert place.tick(after=87) == [] or "نگهبان شب رباته" not in place.card().text
    place.tick(after=3)
    text = place.card().text
    assert words.SQUARE_HOUSE in text and "رباته" in text and "حساب دونفره" in text
    assert place.labels() == [words.BUTTON_SQUARE_NEW, words.BUTTON_CREW_WHY]
    assert place.crew(NIMA) == 10 + (place.row()["state"] == "passed")


@pytest.mark.parametrize("pick", ["p0", "p1", "p2", "p3", "p4", "p5"])
@pytest.mark.parametrize("stands", dares.WAYS)
def test_the_night_guard_is_called_by_his_name_once(monkeypatch, pick, stands):
    monkeypatch.setattr(dares.square, "guess", lambda *_: stands)
    place = Plaza()
    place.open(NIMA, pick=pick)
    place.tick(after=90)
    assert words.SQUARE_HOUSE in place.card().text and f"نگهبان {words.SQUARE_HOUSE}" not in place.card().text


def test_others_cannot_tap_the_secret_buttons():
    place = Plaza()
    place.say(NIMA, "کُری")
    assert place.push(SARA, "p1") == words.REFUSED["square_own"] and place.row()["state"] == "picking"
    place.push(NIMA, "p0")
    assert place.push(SARA, "x") == words.REFUSED["square_own"] and place.row()["state"] == "open"


def test_two_guards_at_once_the_first_counts():
    place = Plaza()
    place.open(NIMA)
    first, second = place.data("g0"), place.data("g1")

    async def both():
        return await asyncio.gather(place.app.square_tap(SARA, "سارا", 1, first), place.app.square_tap(BABAK, "بابک", 1, second))
    popups = place.run(both())
    assert popups[1].text == words.REFUSED["dare_taken"] and place.row()["guard"] == "door"
    for popup in popups:
        if popup.after:
            popup.after.close()


def test_a_double_tap_counts_once():
    place = Plaza()
    place.say(NIMA, "کُری")
    pick, other = place.data("p0"), place.data("p3")
    assert place.touch(NIMA, pick) == place.touch(NIMA, other)  # the first choice stays, and it is said again
    place.push(SARA, place.right())
    place.tick(after=30)
    again = place.data("r")
    place.touch(NIMA, again)
    assert place.touch(NIMA, again) == words.REFUSED["square_one"]
    assert place.store.one("SELECT COUNT(*) FROM dares")[0] == 2


def test_a_revenge_is_only_from_the_two_and_for_the_rival():
    place = Plaza()
    place.open(NIMA, "کُری ۲")
    place.push(SARA, place.right())
    place.tick(after=30)
    assert place.push(BABAK, "r") == words.REFUSED["square_rival"]
    place.push(NIMA, "r")
    assert place.row()["stake"] == 2 and place.card().message_id is None
    place.push(NIMA, "p0")
    assert "سارا" in place.card().text and place.push(BABAK, "g0") == words.REFUSED["dare_not_yours"]
    place.push(SARA, "g0")
    assert place.row()["state"] == "guarded"


def test_a_stake_of_a_button_is_never_more_than_the_player_can_pay():
    """After a loss of six the same stake is too high, but the button must not lead nowhere."""
    place = Plaza()
    place.open(NIMA, "کُری ۳")
    place.push(SARA, place.right())
    place.tick(after=30)
    assert place.crew(NIMA) == 4
    place.push(NIMA, "r")
    assert place.row()["stake"] == 2


def test_the_author_takes_the_card_back():
    place = Plaza()
    place.open(NIMA)
    place.push(NIMA, "x")
    assert "پشیمون" in place.card().text and place.labels() == [words.BUTTON_SQUARE_NEW]
    place.push(SARA, "n1")  # anybody can start a new one there
    assert place.row()["attacker_id"] == dares.person(place.store, SARA)


# ---- when a card cannot be opened

@pytest.mark.parametrize("call, code", [("کُری ۵", "square_range"), ("کُری ۰", "square_range"), ("کُری ۲", "square_poor")])
def test_a_refusal_is_said_in_the_group_at_most_once_a_minute(call, code):
    place = Plaza()
    dares.add_crew(place.store, dares.person(place.store, NIMA), -8, place.now)
    assert [m.text for m in place.say(NIMA, call)] == [words.REFUSED[code]]
    place.now += 59
    assert place.say(NIMA, call) == []
    place.now += 1
    assert len(place.say(NIMA, call)) == 1


def test_a_full_square_says_so():
    place = Plaza()
    for who in (NIMA, SARA, BABAK, MINA):
        place.open(who)
    assert place.say(NIMA, "کُری")[0].text == words.REFUSED["square_one"]
    assert place.say(DARA, "کُری")[0].text == words.REFUSED["square_full"]


def test_after_hours_no_card_opens_but_open_ones_finish():
    place = Plaza(start=EVENING - EVENING % DAY + 65_690)
    place.open(NIMA)
    place.now += 15
    assert place.say(SARA, "کُری")[0].text == words.REFUSED["square_closed"]
    assert place.touch(SARA, "s:0:n1") == words.REFUSED["square_closed"]
    place.push(SARA, place.right())
    place.tick(after=30)
    assert place.row()["state"] == "caught" and place.push(NIMA, "r") == words.REFUSED["square_closed"]


def test_other_words_are_nothing():
    place = Plaza()
    assert place.say(NIMA, "سلام بچه‌ها") == [] and place.store.one("SELECT COUNT(*) FROM dare_people")[0] == 0


@pytest.mark.parametrize("data", ["s:9:g0", "s:0:g0", "s:1:p9", "s:x:g0", "s:1", "s:1:n0"])
def test_a_strange_button_breaks_nothing(data):
    assert Plaza().touch(NIMA, data)


def test_a_button_of_the_square_does_not_reach_a_card_of_another_chat():
    place = Plaza()
    place.send(NIMA)
    assert place.touch(SARA, "s:1:g0") == words.DARE_GONE


# ---- Telegram fails

def test_a_card_that_does_not_arrive_can_be_opened_again():
    place = Plaza()
    place.refuse = lambda message: True
    assert place.say(NIMA, "کُری") == [] and place.store.one("SELECT COUNT(*) FROM dares")[0] == 0
    place.refuse = lambda message: False
    assert len(place.say(NIMA, "کُری")) == 1


def test_without_pictures_a_lost_card_is_sent_once(caplog):
    """The outbox has tried three times already. A second round could bring the card twice."""
    place, asked = Plaza(), []
    place.refuse = lambda message: asked.append(message) or len(asked) == 1
    place.say(NIMA, "کُری")
    assert len(asked) == 1 and not caplog.records


def test_a_tap_brings_back_a_lost_message_number():
    """The bot stopped after the card went out and before its number was saved."""
    place = Plaza()
    place.say(NIMA, "کُری")
    place.store.run("UPDATE dares SET message_id=NULL")
    place.touch(NIMA, place.data("p0"), message_id=55)
    assert place.row()["message_id"] == 55 and place.card().message_id == 55


def test_an_edit_that_did_not_arrive_comes_later():
    place = Plaza()
    place.say(NIMA, "کُری")
    place.refuse = lambda message: True
    place.push(NIMA, "p0")
    place.refuse = lambda message: False
    place.tick(after=30)
    assert "جای تو" in place.card().text


# ---- pictures

PICTURES = {"seat": "file-seat", "passed": "file-passed", "caught": "file-caught"}


def test_each_end_has_its_picture():
    place = Plaza(pictures=PICTURES)
    place.open(NIMA)
    place.push(SARA, place.right())
    place.tick(after=30)
    assert [m.picture for m in place.posts()] == ["file-seat"] * 3 + ["file-caught"]


def test_a_refused_picture_becomes_text_with_one_alarm(caplog):
    place = Plaza(pictures=PICTURES)
    place.refuse = lambda message: message.picture is not None
    with caplog.at_level(logging.ERROR):
        place.open(NIMA)
        place.push(NIMA, "x")
        place.open(SARA)
    assert {m.picture for m in place.posts()} == {None} and len(place.posts()) == 5
    assert len([r for r in caplog.records if r.levelno >= logging.ERROR]) == 1


def test_a_refused_picture_of_the_end_keeps_the_one_of_the_seat():
    place = Plaza(pictures=PICTURES)
    place.refuse = lambda message: message.picture == "file-caught"
    place.open(NIMA)
    place.push(SARA, place.right())
    place.tick(after=30)
    assert place.card().picture == "file-seat" and place.labels()[0] == words.BUTTON_REVENGE


@pytest.mark.parametrize("failure", ["refuse", "lose"])
def test_a_card_that_arrives_in_no_way_blames_no_picture(caplog, failure):
    place = Plaza(pictures=PICTURES)
    setattr(place, failure, lambda message: True)
    with caplog.at_level(logging.ERROR):
        place.say(NIMA, "کُری")
    setattr(place, failure, lambda message: False)
    assert place.say(NIMA, "کُری")[0].picture == "file-seat" and not caplog.records


def test_a_new_card_without_an_answer_is_not_sent_again_as_text(caplog):
    """The photo may have arrived, so the text would be a second card."""
    place, asked = Plaza(pictures=PICTURES), []
    place.lose = lambda message: asked.append(message) or len(asked) == 1
    assert place.say(NIMA, "کُری") == [] and len(asked) == 1
    assert place.say(NIMA, "کُری")[0].picture == "file-seat" and not caplog.records


def test_an_end_without_an_answer_keeps_its_picture_for_the_next_try(caplog):
    place = Plaza(pictures=PICTURES)
    place.open(NIMA)
    place.push(SARA, place.right())
    place.lose = lambda message: True
    place.tick(after=30)
    place.lose = lambda message: False
    place.tick(after=30)
    assert place.card().picture == "file-caught" and not caplog.records


# ---- a crowded evening

def test_votes_wait_while_the_square_is_busy_and_the_rest_does_not():
    place = Plaza()
    place.open(NIMA)
    place.open(BABAK)
    first = place.store.one("SELECT MIN(id) FROM dares")[0]
    place.pass_votes(first, 5)
    quiet = len(place.posts())
    place.app._square_sent.extend([place.now] * 20)
    place.pass_votes(first, 3)
    assert len(place.posts()) == quiet  # the votes are counted, only not shown
    place.touch(SARA, f"s:{first}:g0", message_id=place.row(first)["message_id"])
    assert len(place.posts()) == quiet + 1 and place.labels()[0] == words.dare_vote_label(True, 8)
    place.tick(after=30)
    assert place.row(first)["state"] in ("passed", "caught") and place.row(first)["shown"] == place.row(first)["version"]


def test_votes_that_waited_are_shown_when_there_is_room_again():
    place = Plaza()
    place.open(NIMA)
    place.app._square_sent.extend([place.now] * 20)
    place.pass_votes(1, 2)
    before = len(place.posts())
    place.tick(after=61)
    assert len(place.posts()) == before + 1 and words.dare_vote_label(True, 2) in place.labels()


def test_a_rival_who_comes_during_an_edit_is_shown_right_after_it():
    place = Plaza()
    place.open(NIMA)
    place.now += 11
    out, started, go_on = place.app.out, asyncio.Event(), asyncio.Event()

    async def slow(message):
        if not started.is_set():
            started.set()
            await go_on.wait()
        return await out(message)

    async def both():
        voted = await place.app.square_tap(BABAK, "b", 3, "s:1:v1")
        edit = asyncio.create_task(voted.after)
        await started.wait()
        await (await place.app.square_tap(SARA, "s", 3, "s:1:g0")).after
        go_on.set()
        await edit
    place.app.out = slow
    place.run(both())
    place.tick(after=3)
    assert place.row()["shown"] == place.row()["version"]


# ---- people

def test_a_banned_player_plays_nothing():
    place = Plaza()
    player = place.store.create_player(NIMA, "Fox", place.now)
    place.store.run("UPDATE players SET banned=1 WHERE id=?", player["id"])
    assert place.say(NIMA, "کُری") == [] and place.touch(NIMA, "s:0:n1") and place.posts() == []


def test_a_tap_makes_no_player_of_the_city():
    place = Plaza()
    place.open(NIMA)
    place.push(BABAK, "v1")
    place.push(SARA, "g0")
    assert place.store.one("SELECT COUNT(*) FROM players")[0] == 0


@pytest.mark.parametrize("name", ["", "🔥🔥", "\u202e\u2800", "A" * 60, "علی‌رضا @spam t.me/x 0912"])
def test_strange_names_fit(name):
    place = Plaza(pictures=PICTURES)
    old, NAMES[NIMA] = NAMES[NIMA], name
    try:
        place.open(NIMA, "کُری ۳", "p5")
        place.push(BABAK, "v0")
        place.push(SARA, place.wrong())
        place.tick(after=30)
        place.push(NIMA, "f")
        assert all(0 < len(m.text) <= 1024 for m in place.posts()) and "\u2068\u2069" not in place.card().text
        assert "@spam" not in place.card().text
    finally:
        NAMES[NIMA] = old


def test_the_journal_has_no_names(tmp_path):
    place = Plaza(journal=Journal(tmp_path, clock=lambda: EVENING))
    place.open(NIMA, "کُری ۲")
    place.push(BABAK, "v1")
    place.push(SARA, place.right())
    place.tick(after=30)
    place.push(NIMA, "r")
    written = "".join(path.read_text(encoding="utf-8") for path in tmp_path.iterdir())
    assert f"سر {fa(2)}" in written and "گیر افتاد" in written
    for secret in ("نیما", "سارا", "بابک", str(SQUARE)):
        assert secret not in written


@pytest.mark.parametrize("pick", ["p0", "p1", "p2", "p3", "p4", "p5"])
def test_the_journal_keeps_the_secrets_of_a_running_round(tmp_path, pick):
    """The owner may play too, and can ask for a report at any time."""
    place = Plaza(journal=Journal(tmp_path, clock=lambda: EVENING))
    place.open(NIMA, pick=pick)
    assert "🤫" in place.touch(NIMA, f"s:1:{pick}")  # the author still hears it, also again
    for guard in ("g1", "g2"):
        assert "🛡" in place.touch(SARA, f"s:1:{guard}")
    written = "".join(path.read_text(encoding="utf-8") for path in tmp_path.iterdir())
    told = (*(f"از {way}" for way in words.DARE_WAYS.values()), *words.DARE_AT.values())
    assert "🤫" in written and "🛡" in written and not [way for way in told if way in written]
    assert place.touch(BABAK, "s:1:g0") == words.REFUSED["dare_taken"]
    assert words.REFUSED["dare_taken"] in "".join(path.read_text(encoding="utf-8") for path in tmp_path.iterdir())


def test_the_privacy_text_says_what_is_read_in_the_square():
    assert "«کُری»" in words.PRIVACY


# ---- the hours

class Clocked(Plaza):
    """Every step of the clock, with the doors apart."""

    def doors(self):
        return [m.open for m in self.sent if isinstance(m, Doors)]

    def pass_time(self, until, step=30):
        while self.now < until:
            self.tick(after=step)

    def at(self, clock):
        """Tehran time on the day of EVENING."""
        hour, minute = clock
        return EVENING - EVENING % DAY + (hour * 60 + minute - 210) * 60

    def said(self, start):
        return [m for m in self.sent if isinstance(m, Send) and m.chat_id == SQUARE and m.text.startswith(start)]


OPENED, SUMMED = words.SQUARE_OPENED[:12], "🌙 میدون امشب"


def clocked(hour, minute=0, **options):
    place = Clocked(**options)
    place.now = place.at((hour, minute))
    return place


def test_the_square_opens_and_closes_once_an_evening():
    place = clocked(20)
    place.pass_time(place.at((23, 0)))
    assert place.doors() == [False, True, False] and len(place.said(OPENED)) == 1
    place.pass_time(place.at((23, 0)) + DAY, step=60)
    assert place.doors() == [False, True, False, True, False] and len(place.said(OPENED)) == 2


def test_a_restart_in_the_evening_opens_nothing_twice():
    place = clocked(21, 16)
    place.tick()
    again = Clocked(store=place.store)
    again.now = place.now + 60
    again.tick()
    assert place.doors() == [True] and again.doors() == [] and again.said(OPENED) == []


def test_a_bot_that_starts_at_noon_closes_an_open_square():
    place = clocked(12)
    place.tick()
    assert place.doors() == [False] and place.said("") == []


def test_another_group_gets_its_own_door():
    place = clocked(12)
    place.tick()
    other = Clocked(store=place.store)
    other.app.square_id, other.now = -1008, place.now + 60
    other.tick()
    assert other.doors() == [False]


def test_a_door_that_does_not_move_is_tried_again_with_pauses(tmp_path):
    place = clocked(12, journal=Journal(tmp_path, clock=lambda: EVENING), owner_id=99)
    asked = []
    place.refuse_door = lambda: asked.append(place.now) or True
    place.pass_time(place.now + 1800, step=1)
    gaps = [round(b - a) for a, b in zip(asked, asked[1:])]
    assert gaps[:6] == [10, 20, 40, 80, 160, 300] and set(gaps[6:]) == {300}
    alarms = [m for m in place.sent if isinstance(m, Send) and m.chat_id == 99 and words.SQUARE_STUCK in m.text]
    assert len(alarms) == 1
    place.refuse_door = lambda: False
    place.pass_time(place.now + 301, step=10)
    assert place.doors() == [False]


def test_two_ticks_at_once_move_the_door_once():
    place = clocked(21, 16)

    async def both():
        await asyncio.gather(place.app.tick(), place.app.tick())
    place.run(both())
    assert place.doors() == [True] and len(place.said(OPENED)) == 1


def test_nothing_is_tried_while_telegram_is_away():
    place = clocked(21, 16)
    place.app.link = SimpleNamespace(down=True, outages=lambda: [])
    place.pass_time(place.now + 120)
    assert place.doors() == []
    place.app.link.down = False
    place.tick(after=3)
    assert place.doors() == [True]


def test_the_opening_says_how_to_play_and_has_a_button():
    place = clocked(21, 15)
    place.tick()
    [opening] = place.said(OPENED)
    assert "کُری ۲" in opening.text and [[b.data for b in row] for row in opening.buttons] == [["s:0:n1"]]
    place.touch(NIMA, "s:0:n1")
    assert place.row()["stake"] == 1


@pytest.mark.parametrize("start, clock, until", [(OPENED, (21, 10), (21, 40)), (SUMMED, (21, 40), (22, 30))])
@pytest.mark.parametrize("lost", [1, 2])
def test_a_message_of_the_evening_that_got_lost_comes_again(start, clock, until, lost):
    place, asked = clocked(*clock), []
    out = place.app.out

    async def lossy(message):
        if isinstance(message, Send) and message.text.startswith(start):
            asked.append(place.now)
            if len(asked) <= lost:
                return None
        return await out(message)
    place.app.out = lossy
    if start == SUMMED:
        place.open(NIMA)
    place.pass_time(place.at(until), step=3)
    assert len(place.said(start)) == 1 and len(asked) == lost + 1 and min(b - a for a, b in zip(asked, asked[1:])) >= 10


def test_a_message_of_the_evening_that_never_arrives_is_given_up():
    """Without an answer it may be there each time, and nobody wants to read it all evening."""
    place, asked = clocked(21, 10), []
    out = place.app.out

    async def lossy(message):
        if isinstance(message, Send):
            asked.append(message)
            return None
        return await out(message)
    place.app.out = lossy
    place.pass_time(place.at((21, 44)), step=3)
    assert len(asked) == 3


def test_a_message_of_the_evening_survives_an_error():
    place, failed = clocked(21, 16), []
    out = place.app.out

    async def broken(message):
        if isinstance(message, Send) and not failed:
            failed.append(message)
            raise RuntimeError("something new")
        return await out(message)
    place.app.out = broken
    with pytest.raises(RuntimeError):
        place.tick()
    place.pass_time(place.at((21, 40)), step=10)
    assert len(place.said(OPENED)) == 1


def test_a_slow_message_of_the_evening_is_not_sent_by_the_next_tick():
    place, asked = clocked(21, 16), []
    out = place.app.out

    async def slow(message):
        if isinstance(message, Send):
            asked.append(message)
            await asyncio.sleep(0.02)
        return await out(message)

    async def ticks():
        first = asyncio.create_task(place.app.tick())
        await asyncio.sleep(0.01)
        place.now += 60
        await asyncio.gather(first, place.app.tick())
    place.app.out = slow
    place.run(ticks())
    assert len(asked) == 1


def test_the_night_is_summed_up_after_the_last_card():
    place = clocked(21, 16)
    for bluff in (False, True):  # an honest one is caught, then a bluff gets through
        place.open(NIMA, "کُری", "p1" if bluff else "p0")
        place.push(BABAK, "v1")
        place.push(SARA, place.wrong() if bluff else place.right())
        place.tick(after=30)
    place.open(MINA)
    place.tick(after=90)
    place.now = place.at((21, 44)) + 50
    place.open(DARA)
    place.now += 20
    assert place.said(SUMMED) == [] and place.tick(after=30) is not None and place.said(SUMMED) == []
    place.pass_time(place.at((23, 0)))
    [summary] = place.said(SUMMED)
    assert "۵ نفر" in summary.text and "۴ دست" in summary.text and "۲ تاش" in summary.text
    assert not any(name in summary.text for name in ("نیما", "سارا", "بابک", "Mina", "دارا"))
    again = Clocked(store=place.store)
    again.now = place.now
    again.tick()
    assert again.said(SUMMED) == []


def test_a_night_without_a_round_has_no_summary():
    place = clocked(21, 16)
    place.say(NIMA, "کُری")
    place.pass_time(place.at((23, 0)))
    assert place.said(SUMMED) == []


# ---- a group that is no neighborhood

def test_the_square_never_becomes_a_neighborhood():
    place = clocked(20, 30)
    place.run(place.app.bot_added(SQUARE))
    for text in ("/start", "/heist", "/here", "/top", "/settings on", "/plan"):
        place.group(NIMA, text, chat=SQUARE)
    for data in ("heist", "here", "top"):
        assert place.tap(NIMA, data, chat=SQUARE) == words.BAD_BUTTON
    place.pass_time(place.now + DAY, step=600)
    assert place.store.one("SELECT COUNT(*) FROM neighborhoods")[0] == 1
    assert place.store.one("SELECT COUNT(*) FROM events WHERE kind='heist'")[0] == 0


@pytest.mark.parametrize("city_chat", ["square_id", "news_channel_id"])
def test_a_group_that_was_a_neighborhood_before_stops_being_one(city_chat):
    """The bot was added, and people played, before the owner wrote the number in .env."""
    before = clocked(12)
    before.app.square_id = None
    for chat in (SQUARE, -55, -56):
        before.run(before.app.bot_added(chat))
        before.group(NIMA, "/start", chat=chat)
    after = Clocked(store=before.store, start=before.now + 60)
    after.app.square_id = None
    setattr(after.app, city_chat, SQUARE)
    after.tick()
    after.pass_time(after.now + 7200, step=600)
    events = [m for m in after.sent if getattr(m, "buttons", ()) and m.chat_id == SQUARE]
    assert events == [] and any(m.chat_id == -55 for m in after.sent)
    assert after.store.one("SELECT COUNT(*) FROM neighborhoods WHERE chat_id=?", SQUARE)[0] == 0


def test_what_is_open_in_such_a_group_ends_there_first():
    before = clocked(12)
    before.app.square_id = None
    before.group(NIMA, "/heist", chat=SQUARE)
    assert before.store.one("SELECT state FROM events WHERE kind='heist'")[0] == "join"
    after = Clocked(store=before.store, start=before.now + 60)
    after.tick()
    after.pass_time(after.now + 900, step=30)
    assert [row[0] for row in after.store.all("SELECT state FROM events")] == ["done"]
    assert after.store.one("SELECT COUNT(*) FROM neighborhoods WHERE chat_id=?", SQUARE)[0] == 0


def test_the_square_goes_on_when_its_group_gets_a_new_number(tmp_path):
    place = clocked(21, 16, owner_id=99)
    place.tick()
    place.say(NIMA, "کُری")
    place.run(place.app.bot_added(MOVED))  # Telegram may tell this first
    place.run(place.app.chat_moved(SQUARE, MOVED))
    sent = len(place.sent)
    place.pass_time(place.now + 400)
    later = place.sent[sent:]
    assert [m.open for m in later if isinstance(m, Doors) and m.chat_id == MOVED] == [True]
    assert not any(isinstance(m, Post) for m in later)  # the old card stayed in the old chat
    assert place.say(SARA, "کُری")[0].chat_id == MOVED
    assert place.store.one("SELECT COUNT(*) FROM neighborhoods WHERE chat_id=?", MOVED)[0] == 0


def test_start_in_the_square_posts_the_message_to_pin():
    place = clocked(12)
    place.group(NIMA, "/start@testbot", chat=SQUARE)
    [message] = place.said("")
    assert "۲۱:۱۵" in message.text and "۲۱:۴۵" in message.text
    assert [b.url for row in message.buttons for b in row] == ["https://t.me/testbot?start=square"]
    place.group(SARA, "/start", chat=SQUARE)
    assert len(place.said("")) == 1  # not twice in a moment


def test_the_paper_goes_to_the_square_once():
    place = clocked(20)
    place.dm(NIMA, "/start")
    news.record(place.store, 1, "other", "a story", 5, place.now)
    place.pass_time(place.at((22, 0)))
    assert len(place.said("📰")) == 1


@pytest.mark.parametrize("change", ["moved", "removed"])
def test_the_owner_hears_that_the_square_is_lost(tmp_path, change):
    place = clocked(12, journal=Journal(tmp_path, clock=lambda: EVENING), owner_id=99)
    place.tick()
    if change == "moved":
        place.run(place.app.chat_moved(SQUARE, MOVED))
    else:
        place.app.bot_removed(SQUARE)
    place.tick(after=3)
    [alarm] = [m for m in place.sent if isinstance(m, Send) and m.chat_id == 99]
    assert (f"SQUARE_CHAT_ID={MOVED}" in alarm.text) is (change == "moved") and "SQUARE_CHAT_ID" in alarm.text
    assert str(MOVED)[1:] not in "".join(path.read_text(encoding="utf-8") for path in tmp_path.iterdir())


def test_without_the_setting_nothing_happens():
    place = clocked(20)
    place.app.square_id = None
    place.pass_time(place.at((23, 0)))
    assert place.sent == []


# ---- «خبرم کن»

def calls(messages):
    return [m.chat_id for m in messages if isinstance(m, Send) and m.text == words.SQUARE_SOON]


def called(*people, hour=20, minute=0):
    place = clocked(hour, minute)
    for who in people:
        place.dm(who, "/start square")
    return place


def test_who_asks_is_called_once_a_night_at_2110():
    place = called(NIMA, SARA, hour=21, minute=9)
    assert calls(place.tick(after=30)) == []
    assert calls(place.tick(after=30)) == [NIMA, SARA]
    place.pass_time(place.at((23, 0)))
    assert calls(place.sent) == [NIMA, SARA]
    place.pass_time(place.now + DAY, step=60)
    assert calls(place.sent) == [NIMA, SARA] * 2


def test_who_asks_during_the_night_is_not_called_the_same_night():
    place = called(NIMA, hour=21, minute=20)
    place.pass_time(place.at((23, 0)))
    assert calls(place.sent) == []


def test_a_bot_that_starts_after_the_end_calls_nobody():
    place = called(NIMA)
    place.now = place.at((21, 46))
    assert calls(place.tick()) == []


def test_the_button_stops_the_calls_and_starts_them_again():
    place = called(NIMA)
    [answer] = [m for m in place.sent if m.text.startswith(words.SQUARE_CALLS[True][:10])]
    assert place.buttons(answer) == ["calls"]
    place.tap(NIMA, "calls", chat=NIMA, message_id=5)
    assert place.sent[-1].text == words.SQUARE_CALLS[False]
    place.now = place.at((21, 10))
    assert calls(place.tick()) == []
    place.tap(NIMA, "calls", chat=NIMA, message_id=5)
    assert calls(place.tick()) == [NIMA]


def test_asking_twice_keeps_the_calls_on():
    place = called(NIMA, NIMA)
    place.now = place.at((21, 10))
    assert calls(place.tick()) == [NIMA]


def test_the_call_can_be_stopped_right_there():
    place = called(NIMA)
    place.now = place.at((21, 10))
    [call] = [m for m in place.tick() if isinstance(m, Send) and m.text == words.SQUARE_SOON]
    assert place.buttons(call) == ["calls"]


def test_banned_players_and_who_left_are_not_called():
    place = called(NIMA, SARA, BABAK)
    place.store.run("UPDATE players SET banned=1 WHERE tg_id=?", NIMA)
    leave.go(place.store, place.player(SARA)["id"], place.now, "ghost", "somebody")
    assert place.store.one("SELECT COUNT(*) FROM square_calls")[0] == 2
    place.now = place.at((21, 10))
    assert calls(place.tick()) == [BABAK]


def test_a_new_person_meets_the_city_first():
    place = called(NIMA)
    greeting = words.arrival(place.player(NIMA)["nickname"])
    assert [m.text for m in place.sent] == [greeting, words.SQUARE_CALLS[True]]
    place.sent.clear()
    place.dm(NIMA, "/start square")
    assert place.sent[-1].text == words.SQUARE_CALLS[True]


def test_without_a_square_nobody_is_promised_a_call():
    place = clocked(20)
    place.app.square_id = None
    place.dm(NIMA, "/start square")
    assert words.SQUARE_CALLS[True] not in [m.text for m in place.sent] and place.sent
    place.tap(NIMA, "calls", chat=NIMA)
    assert place.store.one("SELECT COUNT(*) FROM square_calls")[0] == 0


# ---- the owner's numbers, and the way in

def test_stats_have_the_square_only_with_the_setting():
    place = Plaza(owner_id=NIMA)
    place.open(SARA)
    place.push(BABAK, place.right())
    place.tick(after=30)
    place.now += 7200
    place.dm(NIMA, "/stats")
    line = next(line for line in place.sent[-1].text.splitlines() if "میدون" in line)
    assert "۲" in line and "۰ شب از ۷" in place.sent[-1].text
    place.app.square_id = None
    place.dm(NIMA, "/stats")
    assert "میدون" not in place.sent[-1].text


def test_a_finished_dare_elsewhere_shows_the_way_in():
    place = Plaza(square_link="https://t.me/+abc")
    card = place.send(NIMA, chat_type="private")
    place.press(SARA, card, "g2")
    way_in = place.shown(card).buttons[-2]
    assert [(b.text, b.url) for b in way_in] == [(words.BUTTON_SQUARE_COME, "https://t.me/+abc")]


def test_an_open_dare_does_not_show_it_and_without_the_link_nobody_does():
    place = Plaza(square_link="https://t.me/+abc")
    [first, *_] = place.offer(NIMA).rows
    assert not any(b.url for row in first.buttons for b in row)
    place = Plaza()
    card = place.send(NIMA, chat_type="private")
    place.press(SARA, card, "g2")
    assert words.BUTTON_SQUARE_COME not in [b.text for row in place.shown(card).buttons for b in row]


# ---- the crew on the cards

def plain(text):
    return text.replace("\u2068", "").replace("\u2069", "")


def finished(state="caught", **values):
    return dares.Card(**{**dict(
        id=1, state=state, attacker="نیما", rival="سارا", claim="roof", real="window", guard="window", line=0, crowd=True,
        targeted=False, votes=(0, 0), past=(0, 0), score=(0, 4), flagged=None, version=1, stake=2, square=True), **values})


@pytest.mark.parametrize("show, square", [(words.square_card, True), (words.dare, False)])
@pytest.mark.parametrize("values, line", [
    (dict(moved=4, crew=(6, 14)), "🧌 ۴ تا از نوچه‌های نیما رفتن پیش سارا. الان نیما ۶ تا داره و سارا ۱۴ تا."),
    (dict(moved=1, crew=(9, 11)), "🧌 یکی از نوچه‌های نیما رفت پیش سارا. الان نیما ۹ تا داره و سارا ۱۱ تا."),
    (dict(moved=0, crew=(0, 14)), "🧌 نیما دیگه نوچه‌ای نداشت که بره! الان نیما ۰ تا داره و سارا ۱۴ تا."),
    (dict(state="passed", guard="door", moved=2, crew=(12, 8)),
     "🧌 ۲ تا از نوچه‌های سارا رفتن پیش نیما. الان نیما ۱۲ تا داره و سارا ۸ تا."),
    (dict(state="passed", guard="door", moved=0, crew=(12, 0)),
     "🧌 سارا دیگه نوچه‌ای نداشت که بره! الان نیما ۱۲ تا داره و سارا ۰ تا."),
])
def test_the_result_says_whose_crew_went_where(show, square, values, line):
    assert line in plain(show(finished(**{**values, "square": square})))


@pytest.mark.parametrize("square, most", [(True, "۶"), (False, "۳")])
def test_the_limit_of_a_day_is_told(square, most):
    card = finished(moved=0, crew=(4, 16), square=square)
    text = plain((words.square_card if square else words.dare)(card))
    assert f"🧌 از یه نفر روزی بیشتر از {most} تا نوچه نمی‌شه گرفت، پس فقط حساب دونفره ۴ تا جلو رفت." in text


def test_no_text_of_a_dare_speaks_of_honor_any_more():
    assert "آبرو" not in Path(words.__file__).read_text(encoding="utf-8")


def alone(place, stands):
    """A round against the night guard. The author really comes over the roof."""
    dares.square.guess, before = (lambda *_: stands), dares.square.guess
    try:
        place.open(NIMA, pick="p4")
        place.tick(after=90)
    finally:
        dares.square.guess = before
    return plain(place.card().text)


def test_the_first_win_of_the_night_is_told():
    place, told = Plaza(), "🧌 اولین برد امشب نیما جلوی نگهبان شب: یه نوچه اومد پیشش."
    assert "🧌" not in alone(place, "roof")  # caught: it costs nothing, so there is nothing to tell
    assert told in alone(place, "door") and place.crew(NIMA) == 11
    assert "🧌" not in alone(place, "door") and place.crew(NIMA) == 11


@pytest.mark.parametrize("play", ["rival", "alone", "flag"])
def test_every_result_in_the_square_shows_what_a_crew_is_good_for(play):
    place = Plaza()
    place.open(NIMA)
    if play == "alone":
        place.tick(after=90)
    else:
        place.push(SARA, place.right())
        place.tick(after=30)
        if play == "flag":
            place.push(SARA, "f")
    assert place.row()["state"] in ("passed", "caught")
    assert [b.url for b in place.card().buttons[-1]] == ["https://t.me/testbot?start=crew"]


def test_a_card_of_the_square_without_a_result_does_not_show_it():
    place = Plaza()
    place.say(NIMA, "کُری")
    seen = place.labels()
    place.push(NIMA, "p0")
    seen += place.labels()
    place.push(SARA, "g0")
    seen += place.labels()
    place.say(BABAK, "کُری")
    place.push(BABAK, "p0")
    place.push(BABAK, "x")
    assert place.row()["state"] == "cancelled"
    assert words.BUTTON_CREW_WHY not in seen + place.labels()


def test_the_rules_say_what_a_crew_is_for():
    assert "۱ تا ۳ نوچه" in words.SQUARE_RULES and "زندان" in words.SQUARE_RULES and "شناسایی" in words.SQUARE_RULES


@pytest.mark.parametrize("stake", ["۱", "۳"])
def test_an_open_card_says_that_the_night_guard_plays_for_less(stake):
    place = Plaza()
    place.open(NIMA, f"کُری {stake}")
    told = "جلوی اون باخت چیزی کم نمی‌کنه و فقط اولین برد هر شب یه نوچه داره"
    assert told in place.card().text
    place.push(SARA, place.right())
    assert told not in place.card().text  # somebody sat down
    place.tick(after=30)
    place.push(NIMA, "r")
    place.push(NIMA, "p0")
    assert told in place.card().text and "تلافیه" in place.card().text  # he sits down for a revenge too
