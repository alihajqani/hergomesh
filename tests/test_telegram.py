"""The aiogram layer, tested with a Telegram that has no network.

Needs aiogram: run with `.venv/bin/python -m pytest`.
"""

import asyncio
import logging
import time
from contextlib import suppress
from types import SimpleNamespace

import pytest

pytest.importorskip("aiogram")

from aiohttp import ClientError
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import (ClientDecodeError, TelegramBadRequest, TelegramConflictError,
                                TelegramNetworkError, TelegramRetryAfter, TelegramServerError,
                                TelegramUnauthorizedError)
from aiogram.methods import (AnswerCallbackQuery, AnswerInlineQuery, EditMessageMedia, EditMessageText, GetChatMember, GetMe,
                             GetUpdates, SendDice, SendDocument, SendMessage, SendPhoto, SetChatMenuButton, SetChatPermissions,
                             SetMyCommands)
from aiogram.types import Chat, Dice as TelegramDice, Message, ReplyKeyboardMarkup, Update, User

from fakes import Dice, FakeReferee
from hergomesh import __main__ as start
from hergomesh.journal import Journal, JournalHandler
from hergomesh.bot import telegram, texts
from hergomesh.bot.controller import App, Edit, Popup, Send
from hergomesh.config import Config
from hergomesh.game.rules import ROLES
from hergomesh.store import Store

SENT_AT = 1_800_000_000
GROUP = {"id": -1001, "type": "supergroup", "title": "g"}
ME = {"id": 42, "is_bot": True, "first_name": "Hergo", "username": "testbot"}
ANONYMOUS_ADMIN = 1087968824


def user(tg_id, is_bot=False):
    return {"id": tg_id, "is_bot": is_bot, "first_name": "Real Name"}


class FakeTelegram(BaseSession):
    """Remembers every request the bot makes and answers it."""

    def __init__(self, updates=()):
        super().__init__()
        self.updates = list(updates)  # for long polling
        self.requests = []
        self.failures = []  # raised by the next sends and edits
        self.dice = []  # what the next Telegram dice show; then 4
        self.dice_failures = []  # raised by the next dice
        self.answer_failure = None
        self.inline_failure = None
        self.member_status = "member"
        self.poll_failures = []  # raised by the next long polls
        self.start_failures = []  # raised by the requests that the bot makes when it starts
        self.closed = False

    async def close(self):
        self.closed = True

    async def stream_content(self, url, headers=None, timeout=30, chunk_size=65536,
                             raise_for_status=True):
        yield b""

    async def make_request(self, bot, method, timeout=None):
        if isinstance(method, GetUpdates):
            if self.poll_failures:
                raise self.poll_failures.pop(0)
            if not self.updates:
                await asyncio.sleep(3600)
            batch, self.updates = self.updates, []
            return [Update.model_validate(u, context={"bot": bot}) for u in batch]
        self.requests.append(method)
        if isinstance(method, (GetMe, SetMyCommands)) and self.start_failures:
            raise self.start_failures.pop(0)
        if isinstance(method, GetMe):
            return User(**ME)
        if isinstance(method, (SendMessage, EditMessageText, SendPhoto, EditMessageMedia, SetChatPermissions, SendDocument)) and self.failures:
            raise self.failures.pop(0)
        if isinstance(method, AnswerCallbackQuery) and self.answer_failure:
            raise self.answer_failure
        if isinstance(method, AnswerInlineQuery) and self.inline_failure:
            raise self.inline_failure
        if isinstance(method, (SendMessage, SendPhoto, SendDocument)):
            return Message(message_id=len(self.requests), date=SENT_AT,
                           chat=Chat(id=method.chat_id, type="private"))
        if isinstance(method, SendDice):
            if self.dice_failures:
                raise self.dice_failures.pop(0)
            return Message(message_id=len(self.requests), date=SENT_AT,
                           chat=Chat(id=method.chat_id, type="private"),
                           dice=TelegramDice(emoji=method.emoji, value=self.dice.pop(0) if self.dice else 4))
        if isinstance(method, GetChatMember):
            return SimpleNamespace(status=self.member_status)
        return True

    def of(self, kind):
        return [r for r in self.requests if isinstance(r, kind)]


class Chatroom:
    def __init__(self):
        self.telegram = FakeTelegram()
        self.bot = Bot("42:TEST", session=self.telegram)
        self.store = Store(":memory:")
        self.app = App(self.store, FakeReferee(), telegram.Outbox(self.bot), "testbot",
                       rng=Dice(), clock=lambda: 100_000.0, pause=self.no_pause)
        self.dispatcher = telegram.dispatcher(self.app)
        self.number = 0

    async def no_pause(self, seconds):
        pass

    def feed(self, **update):
        self.number += 1
        update = Update.model_validate({"update_id": self.number, **update},
                                       context={"bot": self.bot})
        asyncio.run(self.dispatcher.feed_update(self.bot, update))

    def message(self, tg_id, text=None, chat=None, is_bot=False, **extra):
        self.feed(message={
            "message_id": self.number + 1, "date": SENT_AT, "from": user(tg_id, is_bot),
            "chat": chat or {"id": tg_id, "type": "private"}, "text": text, **extra})

    def tap(self, tg_id, data, message_id=5, chat=None):
        self.feed(callback_query={
            "id": "q1", "from": user(tg_id), "chat_instance": "c", "data": data,
            "message": {"message_id": message_id, "date": SENT_AT, "chat": chat or GROUP,
                        "text": "x"}})

    def membership(self, old, new):
        admin = dict.fromkeys(
            ("can_be_edited", "is_anonymous", "can_manage_chat", "can_delete_messages",
             "can_manage_video_chats", "can_restrict_members", "can_promote_members",
             "can_change_info", "can_invite_users", "can_post_stories", "can_edit_stories",
             "can_delete_stories", "can_send_welcome_messages"), False)

        def member(status):
            extra = {"administrator": admin, "kicked": {"until_date": 0}}.get(status, {})
            return {"status": status, "user": ME, **extra}

        self.feed(my_chat_member={"chat": GROUP, "from": user(1), "date": SENT_AT,
                                  "old_chat_member": member(old), "new_chat_member": member(new)})

    def hood(self):
        return self.store.neighborhood_for_chat(GROUP["id"])


def test_private_start_greets_the_player_by_nickname():
    room = Chatroom()
    room.message(7, "/start")
    sent, _ = room.telegram.of(SendMessage)
    assert sent.chat_id == 7 and room.store.player_by_tg(7)["nickname"] in sent.text
    assert "Real Name" not in sent.text and not isinstance(sent.parse_mode, str)


def test_private_plan_edits_the_waiting_message_and_offers_buttons():
    room = Chatroom()
    room.app.referee.answers = [{"allowed": True, "goal": True, "scene": 1}]
    room.message(7, "می‌خوام کیک همسایه رو بدزدم")
    *_, edit = room.telegram.of(EditMessageText)
    waiting_id = 1  # the first request of this room
    assert edit.chat_id == 7 and edit.message_id == waiting_id and "دزدیدن کیک" in edit.text
    assert edit.reply_markup.inline_keyboard[0][0].callback_data == "scout"


def test_the_menu_keys_stay_under_the_text_box():
    room = Chatroom()
    room.message(7, "/start")
    sent, _ = room.telegram.of(SendMessage)
    assert isinstance(sent.reply_markup, ReplyKeyboardMarkup) and sent.reply_markup.is_persistent
    assert sent.reply_markup.keyboard[0][0].text == texts.KEY_JOBS


def test_a_job_button_is_answered_before_the_referee_thinks():
    room = Chatroom()
    answered = []
    room.app.referee.during = lambda: answered.append(len(room.telegram.of(AnswerCallbackQuery)))
    room.store.create_player(7, "Cat", 0)
    room.tap(7, "job:1:0", chat={"id": 7, "type": "private"})
    assert answered == [1]
    [popup] = room.telegram.of(AnswerCallbackQuery)
    assert not popup.text and not popup.show_alert
    assert "It worked!" in room.telegram.of(SendMessage)[-1].text


def test_a_roll_is_two_telegram_dice_and_the_result_adds_them():
    room = Chatroom()
    room.store.create_player(7, "Cat", 0)
    room.telegram.dice = [6, 5]
    room.tap(7, "job:1:0", chat={"id": 7, "type": "private"})
    dice = room.telegram.of(SendDice)
    assert [(die.chat_id, die.emoji) for die in dice] == [(7, "🎲"), (7, "🎲")]
    waiting, result = room.telegram.of(SendMessage)
    assert "۵ یا بیشتر" in room.telegram.of(EditMessageText)[-1].text  # above the dice
    assert "۶ + ۵ = ۱۱" in result.text
    order = [type(r) for r in room.telegram.requests if isinstance(r, (SendDice, SendMessage))]
    assert order == [SendMessage, SendDice, SendDice, SendMessage]  # the result comes under the dice


def test_a_die_that_does_not_arrive_is_rolled_by_the_game():
    room = Chatroom()
    room.store.create_player(7, "Cat", 0)
    room.app.rng = Dice(0)  # the game's own die shows 1
    room.telegram.dice = [3]
    room.telegram.dice_failures = [TelegramBadRequest(SendDice(chat_id=7), "dice are off")]
    room.tap(7, "job:1:0", chat={"id": 7, "type": "private"})
    assert "۱ + ۳ = ۴" in room.telegram.of(SendMessage)[-1].text


def test_group_heist_has_role_buttons_and_a_link_to_private():
    room = Chatroom()
    room.message(7, "/heist", chat=GROUP)
    [sent] = room.telegram.of(SendMessage)
    roles, link = sent.reply_markup.inline_keyboard
    assert [b.callback_data.split(":")[2] for b in roles] == list(ROLES)
    assert link[0].url == "https://t.me/testbot?start=plan"


def test_group_chatter_and_other_bots_are_ignored():
    room = Chatroom()
    room.message(7, "hi everyone", chat=GROUP)
    room.message(8, "/top", chat=GROUP, is_bot=True)
    room.message(9, None, chat=GROUP, new_chat_title="x")
    assert room.telegram.requests == []


def test_settings_need_a_real_admin():
    room = Chatroom()
    room.message(7, "/settings off", chat=GROUP)
    assert room.hood()["events_on"] == 1
    room.telegram.member_status = "administrator"
    room.message(7, "/settings off", chat=GROUP)
    assert room.hood()["events_on"] == 0


def test_an_anonymous_admin_changes_settings_without_becoming_a_player():
    room = Chatroom()
    room.message(ANONYMOUS_ADMIN, "/settings off", chat=GROUP, is_bot=True, sender_chat=GROUP)
    room.message(ANONYMOUS_ADMIN, "/here", chat=GROUP, is_bot=True, sender_chat=GROUP)
    assert room.hood()["events_on"] == 0 and room.telegram.of(GetChatMember) == []
    assert room.store.player_by_tg(ANONYMOUS_ADMIN) is None


def test_a_button_tap_is_answered_with_a_popup():
    room = Chatroom()
    room.message(7, "/heist", chat=GROUP)
    data = room.telegram.of(SendMessage)[0].reply_markup.inline_keyboard[0][0].callback_data
    room.tap(8, data)
    [answer] = room.telegram.of(AnswerCallbackQuery)
    assert answer.callback_query_id == "q1" and texts.ROLE_NAMES["driver"] in answer.text and answer.show_alert
    assert room.store.player_by_tg(8)


def test_being_added_sends_the_intro_once_and_being_removed_stops_events():
    room = Chatroom()
    room.membership("left", "member")
    room.membership("member", "administrator")
    assert len(room.telegram.of(SendMessage)) == 1 and room.hood()["events_on"] == 1
    room.membership("administrator", "kicked")
    assert room.hood()["events_on"] == 0


def test_an_upgraded_group_keeps_its_neighborhood():
    room = Chatroom()
    room.message(7, "/top", chat=GROUP)
    before = room.hood()["id"]
    room.message(7, None, chat=GROUP, migrate_to_chat_id=-1009)
    assert room.store.neighborhood_for_chat(-1009)["id"] == before


def test_a_flood_limit_is_waited_out():
    session = FakeTelegram()
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    session.failures = [TelegramRetryAfter(SendMessage(chat_id=1, text="x"), "Flood", 5)]
    out = telegram.Outbox(Bot("42:TEST", session=session), sleep=sleep)
    assert asyncio.run(out(Send(1, "hello"))) is not None and waits[0] == 5


def test_a_refused_message_does_not_stop_the_game():
    session = FakeTelegram()
    session.failures = [TelegramBadRequest(SendMessage(chat_id=1, text="x"), "chat not found")]
    out = telegram.Outbox(Bot("42:TEST", session=session))
    assert asyncio.run(out(Send(1, "hello"))) is None


def test_the_clock_keeps_going_past_a_slow_or_broken_tick():
    class Stuck:
        calls = 0

        async def tick(self):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("boom")
            await asyncio.sleep(3600)

    async def scenario():
        app = Stuck()
        clock = asyncio.create_task(telegram.tick_forever(app, every=0.01, finish=0.01))
        await asyncio.sleep(0.1)
        clock.cancel()
        with suppress(asyncio.CancelledError):
            await clock
        return app.calls

    assert asyncio.run(scenario()) >= 3


def test_run_answers_a_message_and_closes_the_session(tmp_path):
    session = FakeTelegram([{"update_id": 1, "message": {
        "message_id": 1, "date": SENT_AT, "chat": {"id": 7, "type": "private"},
        "from": user(7), "text": "/start"}}])
    config = Config("42:TEST", None, None, str(tmp_path / "city.db"), 3, [])
    journal = Journal(tmp_path / "logs")

    async def scenario():
        bot = asyncio.create_task(telegram.run(config, session=session, journal=journal))
        for _ in range(200):
            if session.of(SendMessage):
                break
            await asyncio.sleep(0.01)
        bot.cancel()
        with suppress(asyncio.CancelledError):
            await bot

    asyncio.run(scenario())
    assert session.of(SendMessage)[0].chat_id == 7
    kinds = [entry["kind"] for entry in journal.read(0, 4e9)]
    assert kinds[:2] == ["player", "bot"]  # the running bot fills the journal
    assert len(session.of(SetMyCommands)) == 2 and session.closed


def test_the_running_bot_copies_its_database(tmp_path):
    config = Config("42:TEST", None, None, str(tmp_path / "city.db"), 3, [], backup_dir=str(tmp_path / "backups"))

    async def scenario():
        bot = asyncio.create_task(telegram.run(config, session=FakeTelegram()))
        for _ in range(200):
            if list(tmp_path.glob("backups/hergomesh-*.db")):
                break
            await asyncio.sleep(0.01)
        bot.cancel()
        with suppress(asyncio.CancelledError):
            await bot

    asyncio.run(scenario())
    [copy] = tmp_path.glob("backups/*")
    assert Store(str(copy)).neighborhood(1)


def polling(tmp_path, failures, until):
    """Run the bot through these failed polls and one message; what the journal and session hold."""
    session = FakeTelegram([{"update_id": 1, "message": {
        "message_id": 1, "date": SENT_AT, "chat": {"id": 7, "type": "private"},
        "from": user(7), "text": "/start"}}])
    session.poll_failures = failures
    journal = Journal(tmp_path / "logs")
    handler = JournalHandler(journal)
    root = logging.getLogger()
    root.addHandler(handler)

    async def scenario():
        bot = asyncio.create_task(telegram.run(
            Config("42:TEST", None, None, str(tmp_path / "city.db"), 3, []), session=session, journal=journal))
        for _ in range(1000):
            if until(session, journal):
                break
            await asyncio.sleep(0.01)
        bot.cancel()
        with suppress(asyncio.CancelledError):
            await bot

    try:
        asyncio.run(scenario())
    finally:
        root.removeHandler(handler)
    return session, journal


def test_an_outage_is_one_line_in_the_journal_and_no_alarm(tmp_path):
    down = [TelegramNetworkError(GetUpdates(), "cannot connect") for _ in range(2)]
    session, journal = polling(tmp_path, down, lambda session, _: session.of(SendMessage))
    assert session.of(SendMessage)  # it came back and answered
    logs = [e for e in journal.read(0, 4e9) if e["kind"] == "log"]
    assert len(logs) == 1 and "cannot be reached" in logs[0]["text"]
    assert journal.alarms == []
    assert not logging.getLogger("aiogram.dispatcher").filters  # nothing is left behind


def test_after_being_off_the_running_bot_tells_the_owner(tmp_path):
    path = str(tmp_path / "city.db")
    store = Store(path)
    store.meta_set("telegram_at", time.time() - 3600)
    store.db.close()
    session = FakeTelegram()

    async def scenario():
        bot = asyncio.create_task(telegram.run(Config("42:TEST", 1, None, path, 3, []), session=session))
        for _ in range(200):
            if session.of(SendMessage):
                break
            await asyncio.sleep(0.01)
        bot.cancel()
        with suppress(asyncio.CancelledError):
            await bot

    asyncio.run(scenario())
    [notice] = session.of(SendMessage)
    assert notice.chat_id == 1 and "۱ ساعت" in notice.text


def starting(tmp_path, *failures):
    """Start the bot through these failures; the session after its first answer, or the error."""
    session = FakeTelegram([{"update_id": 1, "message": {
        "message_id": 1, "date": SENT_AT, "chat": {"id": 7, "type": "private"},
        "from": user(7), "text": "/start"}}])
    session.start_failures = list(failures)

    async def scenario():
        bot = asyncio.create_task(telegram.run(
            Config("42:TEST", None, None, str(tmp_path / "city.db"), 3, []), session=session))
        for _ in range(200):
            if session.of(SendMessage) or bot.done():
                break
            await asyncio.sleep(0.01)
        bot.cancel()
        with suppress(asyncio.CancelledError):
            await bot

    asyncio.run(scenario())
    return session


def with_page(tmp_path, url, port=0):
    """Run the bot with this address of the web app; its session."""
    session = FakeTelegram([{"update_id": 1, "message": {
        "message_id": 1, "date": SENT_AT, "chat": {"id": 7, "type": "private"},
        "from": user(7), "text": "/start"}}])
    config = Config("42:TEST", None, None, str(tmp_path / "city.db"), 3, [], web_url=url, web_port=port)

    async def scenario():
        bot = asyncio.create_task(telegram.run(config, session=session))
        for _ in range(200):
            if session.of(SendMessage) or bot.done():
                break
            await asyncio.sleep(0.01)
        bot.cancel()
        with suppress(asyncio.CancelledError):
            await bot

    asyncio.run(scenario())
    return session


def test_the_page_gets_a_button_next_to_the_text_box_and_loses_it_when_it_is_off(tmp_path):
    [button] = with_page(tmp_path, "https://city.example/").of(SetChatMenuButton)
    assert button.menu_button.web_app.url == "https://city.example/"
    [button] = with_page(tmp_path, "").of(SetChatMenuButton)
    assert button.menu_button.type == "default"
    assert with_page(tmp_path, "").of(SetChatMenuButton) == []


@pytest.mark.parametrize("url", ["http://city.example/", "city.example"])
def test_an_address_that_telegram_refuses_leaves_the_bot_working(tmp_path, url, caplog):
    session = with_page(tmp_path, url)
    assert session.of(SendMessage) and session.of(SetChatMenuButton) == []
    assert any("WEB_URL" in record.message for record in caplog.records)


def test_a_dropped_connection_at_the_start_does_not_stop_the_bot(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(telegram, "START_AFTER", (0,), raising=False)
    dropped = TelegramNetworkError(GetMe(), "connection reset by peer")
    session = starting(tmp_path, dropped, dropped, dropped)
    assert session.of(SendMessage) and len(session.of(SetMyCommands)) == 2 and session.closed
    assert sum("cannot be reached" in r.message for r in caplog.records) == 1  # one line, not three


def test_a_dropped_connection_while_the_menus_are_set_is_tried_again(tmp_path, monkeypatch):
    monkeypatch.setattr(telegram, "START_AFTER", (0,), raising=False)
    works = FakeTelegram.make_request

    async def once(self, bot, method, timeout=None):
        if isinstance(method, SetMyCommands) and not self.of(SetMyCommands):
            self.start_failures = [TelegramNetworkError(method, "connection reset by peer")]
        return await works(self, bot, method, timeout)
    monkeypatch.setattr(FakeTelegram, "make_request", once)
    session = starting(tmp_path)
    assert session.of(SendMessage) and len(session.of(SetMyCommands)) == 3


def test_a_wrong_token_stops_the_start_at_once(tmp_path):
    with pytest.raises(TelegramUnauthorizedError):
        starting(tmp_path, TelegramUnauthorizedError(GetMe(), "Unauthorized"))


def test_another_copy_with_the_same_token_is_an_alarm(tmp_path):
    conflict = TelegramConflictError(GetUpdates(), "terminated by other getUpdates request")
    _, journal = polling(tmp_path, [conflict], lambda _, journal: journal.alarms)
    assert "terminated by other" in journal.alarms[0]


def test_start_without_a_token_says_what_is_missing(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    config = Config("", None, None, ":memory:", 3, [])
    monkeypatch.setattr(start, "load_config", lambda: config)
    monkeypatch.setattr(start, "supports_python", lambda version: True)
    with pytest.raises(SystemExit, match="BOT_TOKEN"):
        start.main()
    assert list(tmp_path.iterdir()) == []  # a failed start leaves no log folder


ANY = SendMessage(chat_id=1, text="x")


async def no_wait(seconds):
    pass


@pytest.mark.parametrize("failure", [
    TelegramNetworkError(ANY, "timeout"), TelegramServerError(ANY, "502"),
    ClientDecodeError("not JSON", ValueError(), "<html>")])
@pytest.mark.parametrize("message", [Send(1, "hello"), Edit(1, 5, "hello")])
def test_a_short_outage_does_not_lose_a_message(failure, message):
    session = FakeTelegram()
    session.failures = [failure, failure]
    out = telegram.Outbox(Bot("42:TEST", session=session), sleep=no_wait)
    assert asyncio.run(out(message)) is not None and len(session.requests) == 3
    session.failures = [failure] * 9
    assert asyncio.run(out(message)) is None  # and it gives up without an error


def test_an_old_edit_never_replaces_a_newer_one():
    session = FakeTelegram()
    session.failures = [TelegramRetryAfter(ANY, "Flood", 30)]
    bot = Bot("42:TEST", session=session)

    async def scenario():
        waiting, wake = asyncio.Event(), asyncio.Event()

        async def sleep(seconds):
            waiting.set()
            await wake.wait()

        out = telegram.Outbox(bot, sleep=sleep)
        old = asyncio.create_task(out(Edit(1, 5, "old")))
        await waiting.wait()
        new = asyncio.create_task(out(Edit(1, 5, "new")))
        other = asyncio.create_task(out(Edit(1, 6, "other message")))
        await asyncio.sleep(0)
        wake.set()
        await asyncio.gather(old, new, other)
        return out

    out = asyncio.run(scenario())
    assert [e.text for e in session.of(EditMessageText) if e.message_id == 5] == ["old", "new"]
    assert out._edits == {}


def test_messages_are_spread_out_so_that_telegram_accepts_them():
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    out = telegram.Outbox(Bot("42:TEST", session=FakeTelegram()), sleep=sleep)

    async def crowd():
        await asyncio.gather(*(out(Send(chat, "x")) for chat in range(60)))

    asyncio.run(crowd())
    assert 1.5 < max(waits) < 3  # 60 messages at about 25 a second


def test_a_bad_answer_to_a_popup_is_only_logged():
    room = Chatroom()
    room.telegram.answer_failure = ClientDecodeError("not JSON", ValueError(), "<html>")
    room.tap(8, "city:1")
    assert room.store.player_by_tg(8)


def test_a_slow_tap_is_answered_in_time_and_still_finishes(monkeypatch):
    monkeypatch.setattr(telegram, "ANSWER_WITHIN", 0.01)
    room = Chatroom()
    done = []

    async def slow(*args):
        await asyncio.sleep(0.05)
        done.append(len(room.telegram.of(AnswerCallbackQuery)))
        return Popup()

    room.app.callback = slow
    room.tap(8, "share:1")
    assert done == [1]  # the popup came first


def test_stopping_gives_a_running_tick_time_to_finish():
    finished = []

    class App:
        async def tick(self):
            await asyncio.sleep(0.05)
            finished.append(True)

    async def scenario():
        clock = asyncio.create_task(telegram.tick_forever(App(), every=10))
        await asyncio.sleep(0.01)
        clock.cancel()
        with suppress(asyncio.CancelledError):
            await clock

    asyncio.run(scenario())
    assert finished == [True]


def test_run_first_explains_the_plans_that_a_stop_cut_off(tmp_path):
    path = str(tmp_path / "city.db")
    store = Store(path)
    player = store.create_player(7, "Cat", now=0)["id"]
    store.run("INSERT INTO open_plans(player_id, message_id) VALUES(?, 5)", player)
    store.db.close()
    session = FakeTelegram()

    async def scenario():
        bot = asyncio.create_task(telegram.run(Config("42:TEST", None, None, path, 3, []),
                                               session=session))
        for _ in range(200):
            if session.of(EditMessageText):
                break
            await asyncio.sleep(0.01)
        bot.cancel()
        with suppress(asyncio.CancelledError):
            await bot

    asyncio.run(scenario())
    [edit] = session.of(EditMessageText)
    assert (edit.chat_id, edit.message_id) == (7, 5)


def test_an_unanswered_request_forgets_the_address_of_telegram():
    """On 2026-12-24 a filter answered one DNS question with its own address. aiogram kept that for
    an hour, so the bot was offline while Telegram could be reached."""
    async def ask(failure):
        session = telegram.Session()
        connector = (await session.create_session()).connector
        connector._cached_hosts.add(("api.telegram.org", 443), [{"host": "10.10.34.35"}])

        async def post(*args, **kwargs):
            raise failure
        (await session.create_session()).post = lambda *args, **kwargs: Post(post)
        with pytest.raises(TelegramNetworkError):
            await session.make_request(Bot("1:x", session=session), GetMe())
        kept = ("api.telegram.org", 443) in connector._cached_hosts
        await session.close()
        return kept

    class Post:
        def __init__(self, call):
            self.call = call

        async def __aenter__(self):
            await self.call()

        async def __aexit__(self, *error):
            return False
    assert not asyncio.run(ask(asyncio.TimeoutError()))
    assert not asyncio.run(ask(ClientError("refused")))


def test_blocking_the_bot_in_private_reaches_the_app():
    room = Chatroom()
    seen = []
    room.app.bot_blocked = lambda tg_id, blocked: seen.append((tg_id, blocked))
    for old, new in (("member", "kicked"), ("kicked", "member")):
        member = lambda status: {"status": status, "user": ME, **({"until_date": 0} if status == "kicked" else {})}
        room.feed(my_chat_member={"chat": {"id": 20, "type": "private"}, "from": user(20), "date": SENT_AT,
                                  "old_chat_member": member(old), "new_chat_member": member(new)})
    assert seen == [(20, True), (20, False)]


def test_a_button_of_a_page_opens_it_inside_telegram():
    from hergomesh.bot.messages import Button
    from hergomesh.bot.telegram import markup
    button = markup(((Button("ببین", page="https://game.example"),),)).inline_keyboard[0][0]
    assert button.web_app.url == "https://game.example" and button.callback_data is None
