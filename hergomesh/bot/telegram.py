"""The aiogram layer: Telegram updates go to the App, and its messages go back.

The only module that imports aiogram. Messages are sent without a parse mode, so
nothing a player or the model writes can change their formatting.
"""

import asyncio
import itertools
import json
import logging
from contextlib import suppress
from functools import partial

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.exceptions import (AiogramError, ClientDecodeError, TelegramBadRequest, TelegramNetworkError,
                                TelegramRetryAfter, TelegramServerError)
from aiogram.methods import GetUpdates
from aiogram.types import (BufferedInputFile, BotCommand, BotCommandScopeAllGroupChats,
                           BotCommandScopeAllPrivateChats, CallbackQuery, ChatMemberUpdated, ChatPermissions,
                           ChosenInlineResult, InlineKeyboardButton, InlineKeyboardMarkup, InlineQuery,
                           InlineQueryResultArticle, InlineQueryResultsButton, InputMediaPhoto,
                           InputTextMessageContent, KeyboardButton,
                           MenuButtonDefault, MenuButtonWebApp, Message, ReplyKeyboardMarkup,
                           WebAppInfo)
from aiohttp import ClientSession, FormData, TCPConnector

from hergomesh import backup
from hergomesh.bot import texts
from hergomesh.bot.controller import App
from hergomesh.bot.square import load_pictures
from hergomesh.bot.messages import REFUSED, Card, Document, Doors, Edit, Popup, Post, Roll, Send
from hergomesh.game import square
from hergomesh.link import Link
from hergomesh.referee import Referee
from hergomesh.store import Store
from hergomesh.web import server
from hergomesh.web.stage import Stages

log = logging.getLogger(__name__)

TICK_EVERY = 3
LONGEST_FLOOD_WAIT = 60
RETRY_AFTER = (1, 5)  # seconds before the second and the third try
START_AFTER = (1, 5, 15)  # the same when the bot starts; the last pause repeats
PER_SECOND = 25  # Telegram allows a bot about 30 messages a second
ANSWER_WITHIN = 5  # Telegram forgets a tap after some seconds
FINISH_PLANS = 30  # seconds that running plans get when the bot stops
FINISH_TICKS = 10
GATEWAY_SECONDS = 20  # a request through the gateway that takes longer is stuck
GROUPS = {"group", "supergroup"}
PERMISSIONS = ("can_send_messages", "can_send_audios", "can_send_documents", "can_send_photos", "can_send_videos",
               "can_send_video_notes", "can_send_voice_notes", "can_send_polls", "can_send_other_messages",
               "can_add_web_page_previews", "can_react_to_messages", "can_change_info", "can_invite_users",
               "can_pin_messages", "can_manage_topics")
OPEN_DOOR = {"can_send_messages", "can_react_to_messages"}  # text only, so that nobody floods half an hour with files
SAME = "message is not modified"  # how Telegram refuses an edit that changes nothing
NO_ANSWER = (TelegramNetworkError, TelegramServerError, ClientDecodeError)


def markup(rows):
    if not rows:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=b.text, callback_data=b.data, url=b.url, switch_inline_query=b.query,
                              switch_inline_query_current_chat=b.query_here, style=b.style,
                              web_app=WebAppInfo(url=b.page) if b.page else None) for b in row]
        for row in rows])


def keyboard(rows):
    """The keys under the text box of a private chat."""
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=key) for key in row] for row in rows],
                               resize_keyboard=True, is_persistent=True)


class Outbox:
    """Delivers the App's messages. Returns the message id, or the number of a die,
    or None if it was not delivered. REFUSED: Telegram may take this card with another picture."""

    def __init__(self, bot, sleep=asyncio.sleep):
        self.bot = bot
        self.sleep = sleep
        self._next = 0.0  # when the next request may start
        self._edits = {}  # (chat, message) -> its lock and the newest edit

    async def __call__(self, message):
        if not isinstance(message, Edit):
            return await self._try(message)
        key = (message.chat_id, message.message_id)
        lock = self._edits[key][0] if key in self._edits else asyncio.Lock()
        self._edits[key] = (lock, message)
        try:
            async with lock:  # edits of one message go out in order
                return await self._try(message)
        finally:
            if key in self._edits and self._edits[key][1] is message:
                del self._edits[key]

    def _replaced(self, message):
        """A newer edit of the same message is waiting, so this one is out of date."""
        if not isinstance(message, Edit):
            return False
        newest = self._edits.get((message.chat_id, message.message_id))
        return newest is not None and newest[1] is not message

    async def _try(self, message):
        for pause in (*RETRY_AFTER, None):
            await self._turn()
            if self._replaced(message):
                return message.message_id
            try:
                return await self._deliver(message)
            except TelegramRetryAfter as flood:
                error, wait = flood, min(flood.retry_after, LONGEST_FLOOD_WAIT)
            except NO_ANSWER as outage:
                error, wait = outage, pause
            except AiogramError as refusal:
                if isinstance(message, (Card, Post)) and SAME in str(refusal):
                    return True if isinstance(message, Card) else message.message_id
                error, pause = refusal, None
            if pause is None:
                log.warning("a message was not delivered: %s", error)
                blamed = isinstance(message, Post) and message.picture and isinstance(error, TelegramBadRequest)
                return REFUSED if blamed else None
            await self.sleep(wait)

    async def _turn(self):
        """Spread requests out, so that a message to every group does not hit the limit."""
        now = asyncio.get_running_loop().time()
        start = max(self._next, now)
        self._next = start + 1 / PER_SECOND
        if start > now:
            await self.sleep(start - now)

    async def _deliver(self, message):
        if isinstance(message, Roll):
            sent = await self.bot.send_dice(message.chat_id, emoji="🎲")
            return sent.dice.value
        if isinstance(message, Document):
            sent = await self.bot.send_document(message.chat_id,
                                                message.url or BufferedInputFile(message.data, message.name),
                                                caption=message.caption)
            return sent.message_id
        if isinstance(message, Send):
            below = keyboard(message.keys) if message.keys else markup(message.buttons)
            sent = await self.bot.send_message(message.chat_id, message.text, reply_markup=below)
            return sent.message_id
        if isinstance(message, Doors):
            allowed = OPEN_DOOR if message.open else ()
            await self.bot.set_chat_permissions(
                message.chat_id, ChatPermissions(**{name: name in allowed for name in PERMISSIONS}),
                use_independent_chat_permissions=True)
            return True
        if isinstance(message, Post) and message.message_id is None:
            below = markup(message.buttons)
            sent = await (self.bot.send_photo(message.chat_id, message.picture, caption=message.text, reply_markup=below)
                          if message.picture else self.bot.send_message(message.chat_id, message.text, reply_markup=below))
            return sent.message_id
        if isinstance(message, Post) and message.picture:
            await self.bot.edit_message_media(InputMediaPhoto(media=message.picture, caption=message.text),
                                              chat_id=message.chat_id, message_id=message.message_id,
                                              reply_markup=markup(message.buttons))
            return message.message_id
        if isinstance(message, Card):
            return await self.bot.edit_message_text(text=message.text, inline_message_id=message.inline_id,
                                                    reply_markup=markup(message.buttons))
        await self.bot.edit_message_text(text=message.text, chat_id=message.chat_id,
                                         message_id=message.message_id,
                                         reply_markup=markup(message.buttons))
        return message.message_id


async def _group_message(app, bot, message):
    # An admin who hides their name writes as the group itself.
    anonymous_admin = (message.sender_chat is not None
                       and message.sender_chat.id == message.chat.id)
    if not anonymous_admin and message.from_user.is_bot:
        return  # other bots, and people who write as a channel
    command = message.text.split()[0].partition("@")[0].lower()
    is_admin = anonymous_admin
    if anonymous_admin and command == "/here":
        return  # there is no player behind this message
    if command == "/settings" and not anonymous_admin:
        try:
            member = await bot.get_chat_member(message.chat.id, message.from_user.id)
            is_admin = member.status in ("creator", "administrator")
        except AiogramError as error:
            log.warning("could not check for an admin: %s", error)
    await app.group_message(message.chat.id, message.from_user.id, message.text, is_admin)


async def _answer_tap(query, working):
    """Answer a tap before Telegram forgets it, then finish what it started."""
    work = asyncio.create_task(working)
    done, _ = await asyncio.wait({work}, timeout=ANSWER_WITHIN)
    popup = work.result() if done else Popup(texts.WORKING)
    try:
        await query.answer(popup.text or None, show_alert=popup.alert and bool(popup.text))
    except AiogramError as error:  # for example: the tap is too old to answer
        log.warning("a tap was not answered: %s", error)
    popup = await work
    if popup.after:
        await popup.after


async def _answer_list(query, offer):
    """The list is only for this person and this moment: each one has its own secret order."""
    results = [InlineQueryResultArticle(id=row.id, title=row.title, description=row.hint, reply_markup=markup(row.buttons),
                                        input_message_content=InputTextMessageContent(message_text=row.text))
               for row in offer.rows]
    button = InlineQueryResultsButton(text=offer.note, start_parameter="dare") if offer.note else None
    try:
        await query.answer(results, cache_time=0, is_personal=True, button=button)
    except AiogramError as error:  # for example: the person has already typed on
        log.warning("a list was not shown: %s", error)


def _inside(member):
    if member.status == "restricted":
        return member.is_member
    return member.status not in ("left", "kicked")


def dispatcher(app) -> Dispatcher:
    router = Router()

    @router.message(F.migrate_to_chat_id)
    async def upgraded(message: Message):
        await app.chat_moved(message.chat.id, message.migrate_to_chat_id)

    @router.message(F.chat.type == "private", F.text)
    async def private(message: Message, bot: Bot):
        if message.via_bot and message.via_bot.id == bot.id:
            return  # a card that somebody sent here
        await app.private_message(message.from_user.id, message.text)

    def in_square(message):
        return app.square_id is not None and message.chat.id == app.square_id

    # `func` is also called for what is not there, so `F.text` and `F.message` come before it.
    @router.message(F.text, in_square, F.from_user.is_bot.is_(False), ~F.sender_chat,
                    F.text.func(square.stake_of).is_not(None))
    async def call(message: Message):
        await app.square_text(message.from_user.id, message.from_user.first_name, message.text)

    @router.message(F.chat.type.in_(GROUPS), F.from_user, F.text.startswith("/"))
    async def group(message: Message, bot: Bot):
        await _group_message(app, bot, message)

    @router.callback_query(F.data.startswith("s:"), F.message, F.message.func(in_square))
    async def square_tap(query: CallbackQuery):
        await _answer_tap(query, app.square_tap(query.from_user.id, query.from_user.first_name, query.message.message_id,
                                                query.data, bool(getattr(query.message, "photo", None))))

    @router.callback_query(F.data, F.message)
    async def tap(query: CallbackQuery):
        await _answer_tap(query, app.callback(query.message.chat.id, query.from_user.id,
                                              query.data, query.message.message_id))

    @router.callback_query(F.data, F.inline_message_id)
    async def card_tap(query: CallbackQuery):
        await _answer_tap(query, app.dare_tap(query.from_user.id, query.from_user.first_name, query.inline_message_id,
                                              query.chat_instance, query.data))

    @router.inline_query()
    async def list_cards(query: InlineQuery):
        await _answer_list(query, app.dare_offer(query.from_user.id, query.from_user.first_name, query.query,
                                                 query.chat_type))

    @router.chosen_inline_result(F.inline_message_id)
    async def card_sent(result: ChosenInlineResult):
        app.dare_sent(result.from_user.id, result.inline_message_id, result.result_id)

    @router.my_chat_member(F.chat.type == "private")
    async def blocking(update: ChatMemberUpdated):
        was, now = _inside(update.old_chat_member), _inside(update.new_chat_member)
        if was != now:
            app.bot_blocked(update.from_user.id, not now)

    @router.my_chat_member(F.chat.type.in_(GROUPS))
    async def membership(update: ChatMemberUpdated):
        was, now = _inside(update.old_chat_member), _inside(update.new_chat_member)
        if now and not was:
            await app.bot_added(update.chat.id)
        elif was and not now:
            app.bot_removed(update.chat.id)

    result = Dispatcher()
    result.include_router(router)
    return result


async def _tick(app):
    try:
        await app.tick()
    except Exception:
        log.exception("tick failed")


async def tick_forever(app, every=TICK_EVERY, finish=FINISH_TICKS):
    """Start a tick every few seconds. A slow one does not hold back the next.

    When it is cancelled, the running ticks get `finish` seconds to send what they decided.
    """
    running = set()
    try:
        while True:
            task = asyncio.create_task(_tick(app))
            running.add(task)
            task.add_done_callback(running.discard)
            await asyncio.sleep(every)
    finally:
        if running:
            await asyncio.wait(running, timeout=finish)
        for task in running:
            task.cancel()


def _menu(commands):
    return [BotCommand(command=name, description=text) for name, text in commands]


async def _open_page(bot, app, stages, config):
    """Start the web app and put its button next to the text box. The bot works without it."""
    url, store, page = config.web_url, app.store, None
    if url and not url.startswith("https://"):
        log.error("the web app is off: WEB_URL must start with https://, or Telegram does not open it")
    elif url:
        page = await server.start(app, stages, config.bot_token, config.web_host, config.web_port)
        if page:
            share, base = app.share, url.rstrip("/")
            app.share = lambda name, data: base + share(name, data)
            app.web_url = url
    try:
        if page:
            await _answered(partial(bot.set_chat_menu_button, menu_button=MenuButtonWebApp(
                text=texts.WEB_BUTTON, web_app=WebAppInfo(url=url))))
            store.meta_set("web_button", 1)
        elif store.meta_get("web_button") == "1":  # it leads to a page that is not there
            await _answered(partial(bot.set_chat_menu_button, menu_button=MenuButtonDefault()))
            store.meta_set("web_button", 0)
    except AiogramError as error:
        log.error("the button of the web app was not changed: %s", error)
    return page


async def _answered(request):
    """Make this request until Telegram answers. A dropped connection must not end the start of
    the bot; a refusal, such as a wrong token, does."""
    for tried in itertools.count():
        try:
            return await request()
        except NO_ANSWER as error:
            if not tried:
                log.warning("Telegram cannot be reached, so the start waits: %s", error)
            await asyncio.sleep(START_AFTER[min(tried, len(START_AFTER) - 1)])


class Session(AiohttpSession):
    """Asks for the address of Telegram again after a request without an answer. aiogram keeps an
    address for an hour, and a filter sometimes gives a wrong one, which must not last that long."""

    async def make_request(self, bot, method, timeout=None):
        try:
            return await super().make_request(bot, method, timeout)
        except TelegramNetworkError:
            (await self.create_session()).connector.clear_dns_cache()
            raise


class Gateway(Session):
    """Reaches Telegram through deploy/telegram-gateway.js. A server in Iran loses a connection to
    Cloudflare that has sent some 20 KB, so each request gets its own and is as small as it can be."""

    def __init__(self, base, secret):
        super().__init__(api=TelegramAPIServer.from_base(base), timeout=GATEWAY_SECONDS,
                         json_dumps=partial(json.dumps, ensure_ascii=False))
        self._secret = secret

    async def create_session(self):
        if self._session is None or self._session.closed:
            self._session = ClientSession(connector=TCPConnector(**self._connector_init, force_close=True),
                                          headers={"x-gateway-secret": self._secret})
        return self._session

    def build_form_data(self, bot, method):
        # The usual form writes each Persian letter as six signs. This bot sends no files.
        fields = {key: self.prepare_value(value, bot=bot, files={})
                  for key, value in method.model_dump(warnings=False).items()}
        fields = {key: value for key, value in fields.items() if value}
        form = FormData(quote_fields=False, default_to_multipart=bool(fields))
        for key, value in fields.items():
            form.add_field(key, value)
        return form

    def check_response(self, bot, method, status_code, content):
        if not content.startswith("{"):  # Cloudflare or the Worker; its page may name the token
            raise TelegramNetworkError(method, f"the gateway itself answered, with status {status_code}")
        return super().check_response(bot, method, status_code, content)


def session_for(config):
    return Gateway(config.telegram_base, config.telegram_secret) if config.telegram_base else Session()


def _watch(link):
    """Tell the link how each long poll ends. The bot polls all the time, so that is enough."""
    async def request(send, bot, method):
        if not isinstance(method, GetUpdates):
            return await send(bot, method)
        try:
            result = await send(bot, method)
        except NO_ANSWER as error:
            link.lost(error)
            raise
        except AiogramError:
            link.reached()
            raise
        link.reached()
        return result
    return request


async def run(config, session=None, journal=None):
    bot = Bot(config.bot_token, session=session or session_for(config))
    polling = logging.getLogger("aiogram.dispatcher")
    link = page = None
    try:
        me = await _answered(bot.get_me)
        store = Store(config.db_path)
        link = Link(store)
        link.started()
        bot.session.middleware(_watch(link))
        polling.addFilter(link)
        referee = Referee(config.providers, concurrency=config.llm_concurrency,
                          usage=store.bump_usage, journal=journal)
        stages = Stages(Outbox(bot))
        app = App(store, referee, stages, me.username, config.owner_id,
                  config.news_channel_id, journal=journal, link=link,
                  backup=partial(backup.daily, config.db_path, config.backup_dir) if config.backup_dir else None,
                  square_id=config.square_chat_id, square_link=config.square_link, pictures=load_pictures())
        app.inline = bool(me.supports_inline_queries)
        private = (*texts.PRIVATE_MENU, texts.DARE_MENU) if app.inline else texts.PRIVATE_MENU
        for menu, scope in ((private, BotCommandScopeAllPrivateChats()),
                            (texts.GROUP_MENU, BotCommandScopeAllGroupChats())):
            await _answered(partial(bot.set_my_commands, _menu(menu), scope=scope))
        await app.recover()
        page = await _open_page(bot, app, stages, config)
        clock = asyncio.create_task(tick_forever(app))
        try:
            # The session stays open for the last messages; it is closed below.
            await dispatcher(app).start_polling(bot, close_bot_session=False,
                                                tasks_shutdown_timeout=FINISH_PLANS)
        finally:
            clock.cancel()
            with suppress(asyncio.CancelledError):
                await clock
    finally:
        if page:
            await page.cleanup()
        if link:
            polling.removeFilter(link)
        await bot.session.close()
