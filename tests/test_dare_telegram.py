"""The dare through aiogram, with a Telegram that has no network."""

import asyncio
from contextlib import suppress

import pytest

pytest.importorskip("aiogram")

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.methods import AnswerCallbackQuery, AnswerInlineQuery, EditMessageText, SendMessage, SetMyCommands
from aiogram.types import User

import test_telegram
from hergomesh.bot import telegram, texts
from hergomesh.bot.messages import Button, Card
from hergomesh.config import Config
from hergomesh.store import Store
from test_telegram import GROUP, ME, Chatroom, FakeTelegram, starting, user


class Room(Chatroom):
    def ask(self, tg_id, query="", chat_type="group"):
        self.feed(inline_query={"id": "i1", "from": user(tg_id), "query": query, "offset": "", "chat_type": chat_type})
        return self.telegram.of(AnswerInlineQuery)[-1]

    def choose(self, tg_id, result, inline_id="card1"):
        self.feed(chosen_inline_result={"result_id": result.id, "from": user(tg_id), "query": "",
                                        "inline_message_id": inline_id})

    def press(self, tg_id, button, inline_id="card1"):
        self.feed(callback_query={"id": "q1", "from": user(tg_id), "chat_instance": "c1",
                                  "inline_message_id": inline_id, "data": button.callback_data})
        return self.telegram.of(AnswerCallbackQuery)[-1]


def test_the_list_is_personal_and_never_cached():
    room = Room()
    answer = room.ask(7)
    assert answer.inline_query_id == "i1" and len(answer.results) == 9
    assert answer.cache_time == 0 and answer.is_personal is True  # another person must not get this hand
    first = answer.results[0]
    assert len(first.id.encode()) <= 64 and "Real Name" in first.input_message_content.message_text
    assert not isinstance(first.input_message_content.parse_mode, str)
    assert [len(row) for row in first.reply_markup.inline_keyboard] == [3, 2, 1]


def test_an_empty_list_says_why():
    answer = Room().ask(7, chat_type="channel")
    assert answer.results == [] and answer.button.text == texts.DARE_NO_CHANNEL and answer.button.start_parameter == "dare"


def test_a_card_is_played_in_a_chat_where_the_bot_is_not_a_member():
    room = Room()
    result = room.ask(7, chat_type="private").results[0]
    room.choose(7, result)
    popup = room.press(8, result.reply_markup.inline_keyboard[0][0])
    assert popup.show_alert and popup.text
    [edit] = room.telegram.of(EditMessageText)
    assert edit.inline_message_id == "card1" and edit.chat_id is None and edit.message_id is None
    revenge = edit.reply_markup.inline_keyboard[0][0]
    assert revenge.switch_inline_query_current_chat == "تلافی 1" and revenge.callback_data is None


def test_a_vote_is_a_short_word_and_not_a_window():
    room = Room()
    result = room.ask(7).results[0]
    assert room.press(8, result.reply_markup.inline_keyboard[1][0]).show_alert is False


def test_an_old_tap_still_counts():
    room = Room()
    result = room.ask(7, chat_type="private").results[0]
    room.telegram.answer_failure = TelegramBadRequest(AnswerCallbackQuery(callback_query_id="q1"), "query is too old")
    room.press(8, result.reply_markup.inline_keyboard[0][0])
    assert len(room.telegram.of(EditMessageText)) == 1


def test_a_list_that_comes_too_late_breaks_nothing():
    room = Room()
    room.telegram.inline_failure = TelegramBadRequest(AnswerInlineQuery(inline_query_id="i1", results=[]), "query is too old")
    room.ask(7)


def test_a_card_in_the_chat_with_the_bot_is_not_read_as_a_plan():
    room = Room()
    room.message(7, "🥊 a card", via_bot=ME)
    assert room.telegram.requests == [] and room.store.player_by_tg(7) is None
    room.message(7, "from another bot", via_bot={**ME, "id": 43, "username": "otherbot"})
    assert room.telegram.of(SendMessage)


def outbox(*failures):
    session = FakeTelegram()
    session.failures = list(failures)

    async def sleep(seconds):
        pass

    return session, telegram.Outbox(Bot("42:TEST", session=session), sleep=sleep)


CARD = Card("card1", "x", ((Button("again", query_here="y"), Button("elsewhere", query="")),))


def test_a_card_that_already_looks_like_this_has_arrived():
    refusal = TelegramBadRequest(EditMessageText(text="x"), "Bad Request: message is not modified: ...")
    assert asyncio.run(outbox(refusal)[1](CARD)) is True


def test_a_deleted_card_has_not_arrived():
    refusal = TelegramBadRequest(EditMessageText(text="x"), "Bad Request: MESSAGE_ID_INVALID")
    assert asyncio.run(outbox(refusal)[1](CARD)) is None


def test_an_edit_is_tried_again_after_a_dropped_connection():
    session, out = outbox(TelegramNetworkError(EditMessageText(text="x"), "reset"))
    assert asyncio.run(out(CARD)) is True and len(session.of(EditMessageText)) == 2
    again, elsewhere = session.of(EditMessageText)[-1].reply_markup.inline_keyboard[0]
    assert again.switch_inline_query_current_chat == "y" and elsewhere.switch_inline_query == ""


def test_telegram_is_asked_for_lists_and_choices():
    wanted = Room().dispatcher.resolve_used_update_types()
    assert {"inline_query", "chosen_inline_result"} <= set(wanted)


@pytest.mark.parametrize("on", [True, False])
def test_the_menu_has_the_dare_only_with_inline_mode(tmp_path, monkeypatch, on):
    monkeypatch.setattr(test_telegram, "ME", {**ME, "supports_inline_queries": on})
    session = starting(tmp_path)
    private = next(menu for menu in session.of(SetMyCommands) if menu.scope.type == "all_private_chats")
    assert ("dare" in [command.command for command in private.commands]) is on
    keys = [key.text for row in session.of(SendMessage)[0].reply_markup.keyboard for key in row]
    assert (texts.KEY_DARE in keys) is on


def test_a_round_survives_a_restart_after_each_step(tmp_path):
    """The whole program, stopped and started again after the list, after the guard and before the result."""
    path = str(tmp_path / "city.db")

    def live(update, until):
        session = FakeTelegram([{"update_id": 1, **update}] if update else [])

        async def scenario():
            bot = asyncio.create_task(telegram.run(Config("42:TEST", None, None, path, 3, []), session=session))
            for _ in range(300):
                if session.of(until):
                    break
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.05)
            bot.cancel()
            with suppress(asyncio.CancelledError):
                await bot

        asyncio.run(scenario())
        return session.of(until)

    [answer] = live({"inline_query": {"id": "i1", "from": user(7), "query": "", "offset": "", "chat_type": "group"}},
                    AnswerInlineQuery)
    guard = answer.results[0].reply_markup.inline_keyboard[0][0].callback_data
    [edit] = live({"callback_query": {"id": "q1", "from": user(8), "chat_instance": "c1", "inline_message_id": "card1",
                                      "data": guard}}, EditMessageText)
    assert "نگهبانش رو گذاشت" in edit.text
    store = Store(path)
    store.run("UPDATE dares SET ends_at=ends_at-60")  # a minute later
    store.db.close()
    [result] = live(None, EditMessageText)
    assert result.inline_message_id == "card1" and "نوچه" in result.text and "حساب دونفره" in result.text
