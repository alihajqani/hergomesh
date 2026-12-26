"""The square as people see it: one word, one card, the taps and the clock."""

import asyncio
import logging

import pytest

from hergomesh.bot import texts as words
from hergomesh.bot.messages import Post
from hergomesh.game import dares
from hergomesh.game.rules import fa
from hergomesh.journal import Journal
from test_dare_cards import BABAK, MINA, NAMES, NIMA, SARA, Street

DAY = 86400
SQUARE = -1007
EVENING = 20_005 * DAY + 64_200  # 21:20 in Tehran, a Wednesday
DARA = 15
NAMES[DARA] = "دارا"


class Plaza(Street):
    def __init__(self, **options):
        super().__init__(start=options.pop("start", EVENING), square_id=SQUARE, **options)
        self.refuse = lambda message: False  # which cards Telegram does not take

    async def out(self, message):
        if not isinstance(message, Post):
            return await super().out(message)
        await asyncio.sleep(0)
        if self.refuse(message):
            return None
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
        [data] = [b.data for row in self.card().buttons for b in row if b.data.split(":")[2] == act]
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
    assert "سارا گرفتش" in edits[-1].text.replace("\u2068", "").replace("\u2069", "") and "۴ آبرو" in edits[-1].text
    assert place.labels() == [words.BUTTON_REVENGE, words.BUTTON_FLAG]


def test_the_empty_seat_says_who_wins_how_much():
    place = Plaza()
    place.open(NIMA, "کُری ۲", "p4")
    text = place.card().text
    assert "سر ۲ آبرو" in text and "جای تو" in text and "نیما" in text and "۲ تا می‌گیره" in text and "تو ۴ تا" in text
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
    assert words.SQUARE_HOUSE in text and "رباته" in text and "آبرو رسید" not in text and "حساب دونفره" in text
    assert place.labels() == [words.BUTTON_SQUARE_NEW] and place.honor(NIMA) == 10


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
    assert place.honor(NIMA) == 4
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
    dares._add_honor(place.store, dares.person(place.store, NIMA), -8, place.now)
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


def test_a_card_without_an_answer_of_telegram_blames_no_picture(caplog):
    place = Plaza(pictures=PICTURES)
    place.refuse = lambda message: True
    with caplog.at_level(logging.ERROR):
        place.say(NIMA, "کُری")
    place.refuse = lambda message: False
    assert place.say(NIMA, "کُری")[0].picture == "file-seat" and not caplog.records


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


def test_the_privacy_text_says_what_is_read_in_the_square():
    assert "«کُری»" in words.PRIVACY
