"""The dare as people see it: the inline list, the card, the popups, the clock and the journal."""

import asyncio

import pytest

from hergomesh.bot import texts as words
from hergomesh.bot.messages import Card, Send
from hergomesh.game import dares
from hergomesh.journal import Journal
from hergomesh.store import Store
from test_controller import Town, texts

DAY = 86400
NOON = 20_005 * DAY + 43_200  # 15:30 in Tehran, a Wednesday
NIMA, SARA, BABAK, MINA = 11, 12, 13, 14
NAMES = {NIMA: "نیما", SARA: "سارا", BABAK: "بابک", MINA: "Mina"}
CHAT = "chat-1"


class Street(Town):
    def __init__(self, **options):
        super().__init__(start=options.pop("start", NOON), **options)
        self.app.inline = True
        self.count = 0
        self.lost = 0  # how many of the next edits of a card do not arrive
        self.chats = {}

    async def out(self, message):
        if isinstance(message, Card):
            if self.lost:
                self.lost -= 1
                return None
            self.sent.append(message)
            return True
        return await super().out(message)

    def offer(self, who, query="", chat_type="group"):
        return self.app.dare_offer(who, NAMES[who], query, chat_type)

    def send(self, who, claim="roof", real="roof", query="", chat_type="group", told=True):
        """Tap a row of the list. Returns the id that Telegram gives to the card, and its buttons."""
        offer = self.offer(who, query, chat_type)
        title, hint = words.dare_row(claim, real, False)[0], words.dare_row(claim, real, "حریف" in offer.rows[0].hint)[1]
        [row] = [row for row in offer.rows if (row.title, row.hint) == (title, hint)]
        self.count += 1
        card = f"inline{self.count}"
        if told:
            self.app.dare_sent(who, card, row.id)
        self.chats[card] = [b.data for line in row.buttons for b in line if b.data]
        return card

    def press(self, who, card, act, chat=CHAT):
        [data] = [data for data in self.chats[card] if data.endswith(f":{act}")]

        async def answer():
            popup = await self.app.dare_tap(who, NAMES[who], card, chat, data)
            if popup.after:
                await popup.after
            return popup

        popup = self.run(answer())
        assert len(popup.text) <= 200
        return popup.text

    def shown(self, card):
        """What the card says now."""
        return [m for m in self.sent if isinstance(m, Card) and m.inline_id == card][-1]

    def dare(self, card):
        return self.store.one("SELECT * FROM dares WHERE inline_id=?", card)

    def again(self, card):
        [query] = [b.query_here for row in self.shown(card).buttons for b in row if b.query_here]
        return query

    def crew(self, who):
        return dares.crew(self.store, dares.person(self.store, who), self.now)


def labels(message):
    return [button.text for row in message.buttons for button in row]


# ---- the list and the card

def test_the_list_has_nine_cards_and_each_row_says_what_is_true():
    street = Street()
    offer = street.offer(NIMA)
    assert len({(row.title, row.hint) for row in offer.rows}) == 9
    assert len({row.id for row in offer.rows}) == 9


def test_a_card_shows_the_claim_and_never_the_way():
    street = Street()
    for row in street.offer(NIMA).rows:
        claim = next(way for way in dares.WAYS if words.DARE_WAYS[way] in row.title)
        assert any(line in row.text for line in words.DARE_LINES[claim]) and "نیما" in row.text
        assert "بلوفه؛" not in row.text and "راستشه" not in row.text
        assert len({len(b.data.split(":")) for line in row.buttons for b in line}) == 1
        assert all(len(b.data.encode()) <= 64 for line in row.buttons for b in line)
        assert not any(way in b.data for line in row.buttons for b in line for way in dares.WAYS)


def test_the_guard_the_votes_and_the_flag_are_under_a_card_of_a_group():
    [first, *_] = Street().offer(NIMA).rows
    assert [len(row) for row in first.buttons] == [3, 2, 1] and first.buttons[2][0].text == words.BUTTON_FLAG


def test_in_a_chat_of_two_nobody_votes():
    [first, *_] = Street().offer(NIMA, chat_type="private").rows
    assert [len(row) for row in first.buttons] == [3, 1]


def test_channels_get_no_card():
    offer = Street().offer(NIMA, chat_type="channel")
    assert offer.rows == () and offer.note == words.DARE_NO_CHANNEL


def test_a_banned_player_sends_and_taps_nothing():
    street = Street()
    card = street.send(NIMA)
    street.dm(SARA, "/start")
    street.store.run("UPDATE players SET banned=1 WHERE tg_id=?", SARA)
    assert street.offer(SARA).rows == ()
    assert street.press(SARA, card, "g0") == words.REFUSED["banned"] and street.dare(card)["state"] == "open"


# ---- the round

def test_a_round_in_a_chat_of_two():
    street = Street()
    card = street.send(NIMA, claim="roof", real="window", chat_type="private")
    popup = street.press(SARA, card, "g2")
    assert words.DARE_WAYS["window"] in popup
    text = street.shown(card).text
    assert "نیما" in text and "سارا" in text and words.DARE_WAYS["window"] in text
    assert labels(street.shown(card)) == [words.BUTTON_REVENGE, words.BUTTON_FLAG, words.BUTTON_CREW_WHY]
    assert (street.crew(NIMA), street.crew(SARA)) == (11, 9)


def test_a_round_in_a_group():
    street = Street()
    card = street.send(NIMA)
    street.press(BABAK, card, "v0")
    street.press(MINA, card, "v1")
    popup = street.press(SARA, card, "g2")
    assert words.DARE_AT["roof"] in popup  # only she sees where her guard is
    waiting = street.shown(card)
    assert "سارا" in waiting.text and words.DARE_AT["roof"] not in waiting.text
    assert labels(waiting) == [words.dare_vote_label(True, 1), words.dare_vote_label(False, 1), words.BUTTON_FLAG]
    street.tick(after=59)
    assert street.dare(card)["state"] == "guarded"
    street.tick(after=1)
    text = street.shown(card).text
    assert f"از {words.DARE_WAYS['roof']} اومد" in text and (street.crew(NIMA), street.crew(SARA)) == (8, 12)
    assert "بابک" not in text and "Mina" not in text  # who only votes is not named


def test_two_taps_in_a_row():
    street = Street()
    group, pair = street.send(NIMA), street.send(NIMA, chat_type="private")
    street.press(SARA, group, "g2")
    assert street.press(SARA, group, "g0") == words.DARE_STILL.format(words.DARE_AT["roof"])
    first = street.press(SARA, pair, "g2")
    before = street.crew(SARA)
    assert street.press(SARA, pair, "g2") == first and street.crew(SARA) == before


def test_two_taps_at_the_same_moment():
    street = Street()
    card = street.send(NIMA, chat_type="private")
    data = next(d for d in street.chats[card] if d.endswith(":g2"))

    async def both():
        popups = await asyncio.gather(*(street.app.dare_tap(who, NAMES[who], card, CHAT, data) for who in (SARA, SARA, BABAK)))
        await asyncio.gather(*(popup.after for popup in popups if popup.after))
        return [popup.text for popup in popups]

    first, second, third = street.run(both())
    assert first == second and third == words.REFUSED["dare_over"]
    assert street.crew(SARA) == 12 and street.crew(BABAK) == 10


def test_a_third_person_cannot_take_the_guard():
    street = Street()
    card = street.send(NIMA)
    street.press(SARA, card, "g2")
    before = street.shown(card)
    assert street.press(BABAK, card, "g0") == words.REFUSED["dare_taken"]
    assert street.shown(card) is before and street.crew(BABAK) == 10


def test_the_first_tap_makes_the_card_when_telegram_did_not_tell():
    street = Street()
    card = street.send(NIMA, told=False)
    assert street.dare(card) is None
    street.press(BABAK, card, "v1")
    street.press(SARA, card, "g2")
    assert street.dare(card)["state"] == "guarded"


@pytest.mark.parametrize("data", ["d:nothing:0:g0", "d:x", "d:x:y:g0", "heist", "d:nothing:99999999999999999999:g0"])
def test_a_button_of_no_card(data):
    popup = Street().run(Street().app.dare_tap(SARA, "سارا", "inline9", CHAT, data))
    assert popup.text == words.DARE_GONE


@pytest.mark.parametrize("act", ["g3", "g", "v2", "x", "g-1"])
def test_an_action_that_does_not_exist(act):
    street = Street()
    card = street.send(NIMA)
    data = ":".join((*street.chats[card][0].split(":")[:3], act))
    assert street.run(street.app.dare_tap(SARA, "سارا", card, CHAT, data)).text == words.DARE_GONE
    assert street.dare(card)["state"] == "open"


def test_after_a_day_the_card_says_that_nobody_dared():
    street = Street()
    card = street.send(NIMA)
    street.tick(after=DAY)
    assert words.DARE_NOBODY.format(words.dare_name("نیما")) in street.shown(card).text
    assert labels(street.shown(card)) == [words.BUTTON_DARE_TOO]


# ---- what a crew is good for

def links(message):
    return [button.url for button in message.buttons[-1]]


@pytest.mark.parametrize("guard", ["g0", "g1", "g2"])
@pytest.mark.parametrize("flag", [False, True])
def test_every_finished_card_shows_what_a_crew_is_good_for(guard, flag):
    street = Street()
    card = street.send(NIMA, chat_type="private")
    street.press(SARA, card, guard)
    if flag:
        street.press(SARA, card, "f")
    assert street.dare(card)["state"] in ("passed", "caught")
    assert links(street.shown(card)) == ["https://t.me/testbot?start=crew"]


def test_a_card_without_a_result_does_not_show_it():
    street = Street()
    [row, *_] = street.offer(NIMA).rows
    guarded, peace, expired = (street.send(NIMA) for _ in range(3))
    street.press(SARA, guarded, "g0")
    street.press(NIMA, peace, "f")
    shown = [row, street.shown(guarded), street.shown(peace)]
    street.tick(after=DAY)
    shown.append(street.shown(expired))
    assert [street.dare(card)["state"] for card in (peace, expired)] == ["peace", "expired"]
    assert words.BUTTON_CREW_WHY not in sum(map(labels, shown), [])


def test_the_help_tells_what_is_at_stake():
    text = words.dare_help("testbot")
    assert "سر نوچه" in text and "یکی از نوچه‌هاش میاد پیشت" in text and "۲ تا از نوچه‌هات می‌رن پیشش" in text


# ---- the revenge and the flag

def test_a_revenge_starts_from_the_card_and_waits_for_the_same_rival():
    street = Street()
    first = street.send(NIMA)
    street.press(SARA, first, "g2")
    street.tick(after=60)
    card = street.send(NIMA, query=street.again(first))
    assert "سارا" not in street.offer(NIMA, street.again(first)).rows[0].text  # not before a tap in this chat
    assert street.press(BABAK, card, "g0") == words.REFUSED["dare_not_yours"]
    street.press(BABAK, card, "v1")
    assert "سارا" in street.shown(card).text
    street.press(SARA, card, "g0")
    assert street.dare(card)["state"] == "guarded"


@pytest.mark.parametrize("query", ["تلافی ۱", "تلافي 1", "  تلافی   1 "])
def test_a_revenge_can_also_be_written(query):
    street = Street()
    street.press(SARA, street.send(NIMA, chat_type="private"), "g2")
    assert words.DARE_FOR_RIVAL in street.offer(NIMA, query).rows[0].hint


@pytest.mark.parametrize("query", ["سلام", "تلافی", "تلافی x", "تلافی 99999999999999999999999", "تلافی 77"])
def test_any_other_text_gives_open_cards(query):
    offer = Street().offer(NIMA, query)
    assert len(offer.rows) == 9 and words.DARE_FOR_RIVAL not in offer.rows[0].hint


def test_the_white_flag_ends_the_quarrel():
    street = Street()
    card = street.send(NIMA, chat_type="private")
    street.press(SARA, card, "g2")
    query = street.again(card)
    assert street.press(NIMA, card, "f") == words.DARE_FLAG_UP
    shown = street.shown(card)
    assert words.DARE_FLAGGED.format(words.dare_name("نیما")) in shown.text
    assert labels(shown) == [words.BUTTON_DARE_TOO, words.BUTTON_CREW_WHY]
    assert words.DARE_FOR_RIVAL not in street.offer(SARA, query).rows[0].hint
    assert street.press(BABAK, card, "f") == words.REFUSED["dare_flag"]


def test_a_flag_during_the_vote_stops_the_result():
    street = Street()
    card = street.send(NIMA)
    street.press(SARA, card, "g2")
    street.press(NIMA, card, "f")
    street.tick(after=60)
    assert street.dare(card)["state"] == "peace" and street.crew(SARA) == 10


# ---- when something breaks

def test_the_bot_stops_during_the_vote(tmp_path):
    path = str(tmp_path / "city.db")
    street = Street(store=Store(path))
    card = street.send(NIMA)
    street.press(SARA, card, "g2")
    street.store.db.close()
    back = Street(store=Store(path), start=NOON + 3600)
    back.run(back.app.recover())
    back.tick()
    assert back.dare(card)["state"] == "caught" and "سارا" in back.shown(card).text


def test_the_bot_stops_before_the_result_was_shown(tmp_path):
    path = str(tmp_path / "city.db")
    street = Street(store=Store(path))
    card = street.send(NIMA, chat_type="private")
    street.lost = 1
    street.press(SARA, card, "g2")
    street.store.db.close()
    back = Street(store=Store(path), start=NOON + 60)
    back.tick()
    assert "سارا" in back.shown(card).text and back.crew(SARA) == 12


def test_a_tap_that_waited_while_the_bot_was_off(tmp_path):
    path = str(tmp_path / "city.db")
    street = Street(store=Store(path))
    card, buttons = street.send(NIMA), street.chats
    street.store.db.close()
    back = Street(store=Store(path), start=NOON + DAY + 600)
    back.chats = buttons
    back.run(back.app.recover())
    back.tick()
    back.press(SARA, card, "g2")
    assert back.dare(card)["state"] == "guarded"


class Broken:
    """The link to Telegram, as the App sees it."""
    down = True

    def outages(self):
        return []


def test_while_telegram_cannot_be_reached_nothing_is_lost():
    link = Broken()
    street = Street(link=link)
    link.down = False
    voting, idle = street.send(NIMA), street.send(BABAK)
    street.press(SARA, voting, "g2")
    link.down = True
    assert [m for m in street.tick(after=DAY) if isinstance(m, Card)] == []  # no edit is wasted
    assert street.dare(voting)["state"] == "caught" and street.crew(SARA) == 12
    assert street.dare(idle)["state"] == "open"  # somebody may have tapped in time
    link.down = False
    street.tick(after=3)
    assert "سارا" in street.shown(voting).text
    street.press(MINA, idle, "g0")
    assert street.dare(idle)["state"] == "guarded"


def test_an_edit_that_does_not_arrive_is_sent_again():
    street = Street()
    card = street.send(NIMA, chat_type="private")
    street.lost = 1
    street.press(SARA, card, "g2")
    assert not [m for m in street.sent if isinstance(m, Card)]
    street.tick(after=3)
    assert not [m for m in street.sent if isinstance(m, Card)]
    street.tick(after=20)
    assert "سارا" in street.shown(card).text


def test_overlapping_ticks_send_an_edit_once():
    street = Street()
    card = street.send(NIMA, chat_type="private")
    street.lost = 1
    street.press(SARA, card, "g2")
    street.now += 60
    real, edits = street.app.out, []

    async def slow(message):
        if isinstance(message, Card):
            edits.append(message)
            await asyncio.sleep(0.01)
        return await real(message)

    async def ticks():
        await asyncio.gather(street.app.tick(), street.app.tick())

    street.app.out = slow
    street.run(ticks())
    assert len(edits) == 1


def test_many_votes_are_few_edits():
    street = Street()
    card = street.send(NIMA)
    for voter in range(100, 130):
        NAMES[voter] = "x"
        street.press(voter, card, "v1")
    assert len([m for m in street.sent if isinstance(m, Card)]) == 1
    street.tick(after=10)
    assert words.dare_vote_label(True, 30) in labels(street.shown(card))


def test_a_broken_card_does_not_stop_the_others(monkeypatch):
    street = Street()
    first, second = street.send(NIMA), street.send(BABAK)
    street.press(SARA, first, "g2"), street.press(MINA, second, "g2")
    real = dares.close

    def close(store, dare_id, now):
        if dare_id == street.dare(first)["id"]:
            raise RuntimeError("boom")
        real(store, dare_id, now)

    monkeypatch.setattr(dares, "close", close)
    street.tick(after=60)
    assert street.dare(second)["state"] == "caught"


# ---- the private word

def test_a_caught_attacker_hears_in_private_that_it_is_their_turn():
    street = Street()
    street.dm(NIMA, "/start")
    card = street.send(NIMA, chat_type="private")
    street.press(SARA, card, "g2")
    [note] = [m for m in street.tick(after=600) if isinstance(m, Send)]
    assert note.chat_id == NIMA and note.text == words.DARE_YOUR_TURN and "سارا" not in note.text
    assert note.buttons[0][0].query == f"{words.DARE_AGAIN} {street.dare(card)['id']}"
    assert not [m for m in street.tick(after=3) if isinstance(m, Send)]


# ---- names and ids stay out of the journal and the city

@pytest.mark.parametrize("act", ["g0", "g1", "g2"])
def test_the_journal_does_not_tell_where_the_guard_stands_before_the_end(tmp_path, act):
    street = Street(journal=Journal(tmp_path, clock=lambda: NOON))
    card = street.send(NIMA)
    for _ in range(2):
        assert "🛡" in street.press(SARA, card, act)
    written = "".join(path.read_text(encoding="utf-8") for path in tmp_path.iterdir())
    assert "نگهبان" in written and not [way for way in words.DARE_AT.values() if way in written]


def test_the_journal_has_no_telegram_name_or_id(tmp_path):
    street = Street(journal=Journal(tmp_path, clock=lambda: NOON))
    tg_ids = {7_700_000_001: "نیما", 7_700_000_002: "سارا", 7_700_000_003: "بابک"}
    NAMES.update(tg_ids)
    one, two, three = tg_ids
    street.dm(one, "/start")
    card = street.send(one)
    street.press(three, card, "v1")
    street.press(two, card, "g2")
    street.tick(after=60)
    street.press(two, card, "f")
    street.tick(after=600)
    written = "".join(path.read_text(encoding="utf-8") for path in tmp_path.iterdir())
    assert "کُری" in written  # what happened is there
    for secret in (*tg_ids.values(), *map(str, tg_ids), "inline1", CHAT):
        assert secret not in written


def test_people_of_a_card_do_not_become_players():
    street = Street()
    card = street.send(NIMA)
    street.press(BABAK, card, "v1")
    street.press(SARA, card, "g2")
    assert street.store.one("SELECT COUNT(*) FROM players")[0] == 0


def test_names_are_forgotten_by_the_clock():
    street = Street()
    card = street.send(NIMA, chat_type="private")
    street.press(SARA, card, "g2")
    street.tick(after=2 * DAY)
    assert street.dare(card)["names"] == "{}"
    before = len(street.sent)
    assert street.press(NIMA, card, "f") == words.DARE_FLAG_UP and len(street.sent) == before


# ---- where it starts

def test_the_key_of_the_dare_is_there_only_when_inline_mode_is_on():
    street = Street()
    street.dm(NIMA, "/start")
    assert words.KEY_DARE in [key for row in street.sent[-1].keys or street.sent[0].keys for key in row]
    street.dm(NIMA, words.KEY_DARE)
    assert "@testbot" in street.sent[-1].text and street.sent[-1].buttons[0][0].query == ""
    street.app.inline = False
    street.dm(NIMA, "/top")
    assert words.KEY_DARE not in [key for row in street.sent[-1].keys for key in row]
    street.dm(NIMA, "/dare")
    assert street.sent[-1].text == words.DARE_OFF and not street.sent[-1].buttons


def test_the_first_list_proves_that_inline_mode_is_on():
    street = Street()
    street.app.inline = False
    street.offer(NIMA)
    assert street.app.inline is True


def test_a_new_person_from_the_list_gets_the_rules_of_the_dare():
    street = Street()
    street.dm(NIMA, "/start dare")
    assert "@testbot" in texts(street.sent)


def test_the_owner_sees_the_revenge_rate():
    from hergomesh import stats
    street = Street()
    first = street.send(NIMA, chat_type="private")
    street.press(SARA, first, "g2")
    street.send(NIMA, query=street.again(first))
    numbers = stats.report(street.store, street.now + DAY)
    assert numbers["dares"] == {"cards": 2, "finished": 1, "people": 2, "rate": (100, 1)}
    assert "۱۰۰٪ از ۱" in words.stats(numbers)


# ---- the words on the card

def finished(claim="door", real="door", guard="g1", votes=()):
    street = Street()
    card = street.send(NIMA, claim=claim, real=real)
    for voter, act in votes:
        street.press(voter, card, act)
    street.press(SARA, card, guard)
    street.tick(after=60)
    return street.shown(card).text


def test_a_newcomer_reads_what_the_round_is_about():
    for chat_type in ("group", "private"):
        text = Street().offer(NIMA, chat_type=chat_type).rows[0].text
        assert "قلکت" in text and "راست می‌گه یا بلوفه" in text


def test_the_card_does_not_say_that_nobody_believed_when_the_voters_did():
    text = finished(votes=[(BABAK, "v1"), (MINA, "v1")])
    assert "کسی باور نکرد" not in text and "حریف باور نکرد" in text


@pytest.mark.parametrize("votes, line", [
    ([(BABAK, "v1")], "🗳 ۱ نفر گفت راست می‌گه و هیچ‌کس نگفت بلوفه."),
    ([(BABAK, "v0"), (MINA, "v0")], "🗳 ۲ نفر گفتن بلوفه و هیچ‌کس نگفت راست می‌گه."),
    ([(BABAK, "v0"), (MINA, "v1")], "🗳 ۱ نفر گفت راست می‌گه و ۱ نفر گفت بلوفه.")])
def test_votes_read_like_a_sentence(votes, line):
    text = finished(votes=votes)
    assert line in text and "۰ نفر" not in text


def test_the_flag_says_what_it_means():
    street = Street()
    card = street.send(NIMA)
    assert "حریفت" in street.press(NIMA, card, "f")
