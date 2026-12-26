"""The square through aiogram, with a Telegram that has no network."""

import asyncio

import pytest

pytest.importorskip("aiogram")

from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import AnswerCallbackQuery, EditMessageMedia, EditMessageText, SendMessage, SendPhoto, SetChatPermissions

from hergomesh.bot.messages import Button, Doors, Post
from hergomesh.journal import Journal
from test_controller import Town
from test_dare_telegram import Room, outbox

SQUARE = -1007
ROWS = ((Button("yes", "s:1:g0", style="success"), Button("no", "s:1:x", style="danger"), Button("plain", "s:1:v1")),)


def deliver(message, *failures):
    session, out = outbox(*failures)
    return session, asyncio.run(out(message))


def test_a_card_with_a_picture_is_a_photo_with_a_caption():
    session, sent = deliver(Post(SQUARE, None, "the words", ROWS, "file1"))
    [photo] = session.of(SendPhoto)
    assert (photo.chat_id, photo.photo, photo.caption, sent) == (SQUARE, "file1", "the words", 1)
    assert not isinstance(photo.parse_mode, str) and len(photo.reply_markup.inline_keyboard[0]) == 3


def test_an_edit_changes_the_picture_and_the_words_together():
    session, sent = deliver(Post(SQUARE, 9, "the end", ROWS, "file2"))
    [edit] = session.of(EditMessageMedia)
    assert (edit.chat_id, edit.message_id, edit.media.media, edit.media.caption) == (SQUARE, 9, "file2", "the end")
    assert edit.media.type == "photo" and not isinstance(edit.media.parse_mode, str) and edit.reply_markup and sent == 9


def test_a_card_without_a_picture_is_a_text():
    session, sent = deliver(Post(SQUARE, None, "a", ROWS))
    assert session.of(SendMessage)[0].text == "a" and sent == 1
    session, sent = deliver(Post(SQUARE, 9, "b", ROWS))
    assert session.of(EditMessageText)[0].text == "b" and sent == 9


@pytest.mark.parametrize("picture", [None, "file1"])
def test_an_edit_that_changes_nothing_has_arrived(picture):
    refusal = TelegramBadRequest(EditMessageText(text="x"), "Bad Request: message is not modified: ...")
    assert deliver(Post(SQUARE, 9, "b", ROWS, picture), refusal)[1] == 9


def test_a_refused_card_has_not_arrived():
    refusal = TelegramBadRequest(SendPhoto(chat_id=1, photo="x"), "Bad Request: wrong file identifier")
    assert deliver(Post(SQUARE, None, "b", ROWS, "old"), refusal)[1] is None


def test_buttons_have_colors():
    session, _ = deliver(Post(SQUARE, None, "a", ROWS))
    row = session.of(SendMessage)[0].reply_markup.inline_keyboard[0]
    assert [button.style for button in row] == ["success", "danger", None]


@pytest.mark.parametrize("open_, allowed", [(True, {"can_send_messages", "can_react_to_messages"}), (False, set())])
def test_the_door(open_, allowed):
    session, moved = deliver(Doors(SQUARE, open_))
    [request] = session.of(SetChatPermissions)
    said = request.permissions.model_dump()
    assert moved is True and request.chat_id == SQUARE and request.use_independent_chat_permissions is True
    assert {name for name, value in said.items() if value} == allowed
    assert all(said[name] is False for name in said if name.startswith("can_send_") and name not in allowed)


def test_a_door_that_does_not_move():
    refusal = TelegramBadRequest(SetChatPermissions(chat_id=1, permissions={}), "not enough rights")
    assert deliver(Doors(SQUARE, True), refusal)[1] is None


def test_the_journal_gets_no_name_from_a_card(tmp_path):
    town = Town(journal=Journal(tmp_path))
    town.run(town.app.out(Post(SQUARE, None, "Nima against Sara", ROWS, note="card 1 is open")))
    town.run(town.app.out(Doors(SQUARE, True)))
    written = "".join(path.read_text(encoding="utf-8") for path in tmp_path.iterdir())
    assert "card 1 is open" in written and "Nima" not in written and str(SQUARE) not in written


# ---- through the dispatcher

class Plaza(Room):
    def __init__(self, square_id=SQUARE):
        super().__init__()
        self.app.square_id = square_id
        self.app.clock = lambda: 20_005 * 86_400 + 64_200.0
        self.chat = {"id": SQUARE, "type": "supergroup", "title": "the square"}

    def say(self, text, tg_id=7, chat=None, **extra):
        before = len(self.telegram.requests)
        self.message(tg_id, text, chat=chat or self.chat, **extra)
        return self.telegram.requests[before:]


def test_one_word_opens_a_card_and_a_tap_plays_it():
    room = Plaza()
    [card] = room.say("کُری ۲")
    assert isinstance(card, SendMessage) and card.chat_id == SQUARE and "Real Name" in card.text
    room.tap(7, card.reply_markup.inline_keyboard[0][0].callback_data, message_id=1, chat=room.chat)
    [edit] = room.telegram.of(EditMessageText)
    assert edit.message_id == 1 and room.telegram.of(AnswerCallbackQuery)[-1].show_alert
    assert room.store.player_by_tg(7) is None and room.store.one("SELECT COUNT(*) FROM neighborhoods")[0] == 1


def test_nothing_else_that_is_written_there_is_read(tmp_path):
    room = Plaza()
    room.app.journal = Journal(tmp_path)
    assert room.say("سلام، کُری نداریم؟") == [] and room.say("کُری", is_bot=True) == []
    assert room.say("کُری", sender_chat=room.chat) == [] and room.say("کُری", tg_id=1087968824, sender_chat=room.chat) == []
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("square_id", [SQUARE, None])
def test_the_word_means_nothing_in_other_groups(square_id):
    room = Plaza(square_id)
    assert room.say("کُری", chat={"id": -1001, "type": "supergroup", "title": "g"}) == []


def test_without_the_setting_there_is_no_square():
    assert Plaza(None).say("کُری") == []
