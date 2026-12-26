"""The square on its cards: the word that opens one, and the taps. A part of `App`.

The rules are in `game/dares.py` and `game/square.py`; how a card is kept up to date is in `bot/dare.py`.
Cards show Telegram names, so the journal gets notes and popups, which have none.
"""

import json
import logging
import re
from collections import deque
from pathlib import Path

from hergomesh.bot import texts
from hergomesh.bot.messages import REFUSED, Button, Doors, Popup, Post, Send
from hergomesh.game import dares, opening, square
from hergomesh.game.errors import Refused

DAY = square.DAY

log = logging.getLogger(__name__)

BUTTONS = {"calls": ()}
_BUTTON = re.compile(r"s:(\d{1,15}):(p[0-5]|x|g[012]|v[01]|f|r|n[1-3])")
SAY_AGAIN = 60  # seconds before the same refusal is said in the group again
KNOCK = (10, 300)  # seconds before a door that did not move is tried again: at first, and at most
STUCK_AFTER = 3  # tries before the owner hears of it
SAY_WITHIN = 600  # seconds, more than the outbox needs for one message with all its tries
SAY_TRIES = 3  # for a message of the evening; without an answer it may have arrived each time
BUSY = 12  # requests in a minute after which votes wait: Telegram takes about 20 in one group, and cards go first
SEAT = "seat"  # the picture of every card that has no result
KINDS = {SEAT, "passed", "caught"}
PICTURES = Path(__file__).with_name("pictures.json")  # written by scripts/banners.py


def load_pictures(path=PICTURES) -> dict:
    """The ids of the pictures that Telegram has. All of them or none: then the cards are plain text."""
    try:
        found = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    ready = isinstance(found, dict) and set(found) == KINDS and all(isinstance(v, str) and v for v in found.values())
    return found if ready else {}


class Square:
    def _square_buttons(self, card):
        rows = tuple(tuple(Button(label, f"s:{card.id}:{act}", style=style) for label, act, style in row)
                     for row in texts.square_buttons(card))
        return rows + self._crew_row(card)

    async def _to_square(self, message):
        self._square_sent.append(self.clock())
        return await self.out(message)

    def _square_busy(self) -> bool:
        while self._square_sent and self._square_sent[0] <= self.clock() - 60:
            self._square_sent.popleft()
        return len(self._square_sent) >= BUSY

    # ---- the hours

    async def _tick_square(self, now):
        if self.square_id is None or self._offline():
            return
        await self._move_door(now)
        await self._welcome(now)
        for tg_id in square.to_call(self.store, now):
            with self.at(tg_id):
                await self._send(tg_id, texts.SQUARE_SOON, self._call_rows(True))
        await self._sum_up_night(now)

    async def _move_door(self, now):
        """Open or close the chat when it is not as it should be, also after a restart."""
        wanted = square.is_open(now)
        state = f"{self.square_id}:{int(wanted)}"  # with the group, because the owner may choose another one
        if self._door_moving or now < self._door_at or self.store.meta_get("square_door") == state:
            return
        self._door_moving = True  # before the request, so the next tick does not repeat it
        try:
            if await self.out(Doors(self.square_id, wanted)) is None:
                self._door_tries += 1
                self._door_at = now + min(KNOCK[0] * 2 ** (self._door_tries - 1), KNOCK[1])
                if self._door_tries == STUCK_AFTER:
                    self._warn(texts.SQUARE_STUCK)
                return
            self._door_tries = 0
            self.store.meta_set("square_door", state)
        finally:
            self._door_moving = False

    async def _welcome(self, now):
        """How to play, when the chat is open."""
        if square.is_open(now) and self.store.meta_get("square_door") == f"{self.square_id}:1":
            await self._say_once("square_hello", now, lambda: (
                texts.SQUARE_OPENED, ((Button(texts.BUTTON_SQUARE_NEW, "s:0:n1", style="success"),),)))

    async def _say_once(self, what, now, write):
        """One message an evening. It counts as said when it has arrived, or after some tries. `write` returns
        its text and buttons, or None when there is nothing to say."""
        said = f"{self.square_id}:{int(now // DAY)}"  # with the group, as for the door
        tries, again_at = self._saying.get((what, said), (0, now))
        if now < again_at or self.store.meta_get(what) == said:
            return
        message = write()
        if message:
            self._saying[what, said] = tries + 1, now + SAY_WITHIN  # before the request, so the next tick does not repeat it
            arrived = await self._to_square(Send(self.square_id, *message)) is not None
            if not arrived and tries + 1 < SAY_TRIES:
                self._saying[what, said] = tries + 1, self.clock() + KNOCK[0]
                return
        self._saying.pop((what, said), None)
        self.store.meta_set(what, said)

    async def _sum_up_night(self, now):
        """One message when the last card of the evening is over."""
        def write():
            night = square.night(self.store, int(now // DAY))
            return (texts.square_night(night),) if night.rounds else None
        if now % DAY >= square.CLOSES and not dares.live(self.store):
            await self._say_once("square_night", now, write)

    def _warn(self, text):
        """Tell the owner. Not through the log, because the text may have the number of a group."""
        if self.journal:
            self.journal.alarm(text)

    async def _show_rules(self):
        """The message that the owner pins."""
        if not self._repeated("square", "/start"):
            await self._to_square(Send(self.square_id, texts.SQUARE_RULES, (
                (Button(texts.BUTTON_SQUARE_CALL, url=texts.square_call_link(self.bot_username)),),)))

    # ---- «خبرم کن»

    @staticmethod
    def _call_rows(on):
        return ((Button(texts.BUTTON_SQUARE_CALLS[on], "calls"),),)

    async def _start_calls(self, tg_id, player):
        """Somebody came from the message that is pinned in the square."""
        if opening.fresh(self.store, player["id"]):
            await self._reply(tg_id, texts.arrival(player["nickname"]))
        square.call(self.store, player["id"], self.clock())
        await self._send(tg_id, texts.SQUARE_CALLS[True], self._call_rows(True))

    async def _on_calls(self, tap):
        if self.square_id is None:
            return Popup(texts.BAD_BUTTON)
        on = square.toggle_call(self.store, tap.player["id"], self.clock())
        return Popup(after=self._finish(tap.chat_id, tap.message_id, texts.SQUARE_CALLS[on], self._call_rows(on)))

    # ---- a new card

    async def square_text(self, tg_id, name, text):
        """Somebody wrote in the square. Only a call for a duel is read."""
        stake = square.stake_of(text)
        if stake is None or self._kept_out(tg_id):
            return
        self._record("player", texts.square_call(stake), tg_id)
        try:
            dare_id = self._new_card(tg_id, name, stake)
        except Refused as refused:
            if not self._repeated("square", refused.code, every=SAY_AGAIN):
                await self._to_square(Send(self.square_id, texts.REFUSED[refused.code]))
            return
        await self._post_card(dare_id)

    def _new_card(self, tg_id, name, stake, again=None) -> int:
        now = self.clock()
        if not square.is_open(now):
            raise Refused("square_closed")
        return dares.open_square(self.store, tg_id, name, stake, now, again)

    def _affordable(self, tg_id, stake):
        """The stake of a button, or less when the crew of this player is too small for it."""
        return min(stake, dares.highest_stake(self.store, tg_id, self.clock()))

    async def _post_card(self, dare_id):
        card = dares.card(self.store, dare_id)
        seat = None if SEAT in self._refused else self.pictures.get(SEAT)
        message_id, picture = await self._first_that_arrives(card, None, (SEAT, seat), (None, None))
        if message_id is None:
            dares.drop(self.store, dare_id)
        else:
            dares.posted(self.store, dare_id, message_id, picture is not None)

    # ---- pictures

    async def _show_square(self, card):
        """Edit a card. A message with a picture keeps one, a message without one never gets it."""
        if not card.pictured:
            return (await self._first_that_arrives(card, card.message_id, (None, None)))[0]
        kind = card.state if card.state in self.pictures and card.state not in self._refused else SEAT
        return (await self._first_that_arrives(card, card.message_id, (kind, self.pictures.get(kind)),
                                               (SEAT, self.pictures.get(SEAT))))[0]

    async def _first_that_arrives(self, card, message_id, *pictures):
        """(message id, picture). Telegram may refuse a picture: then the next one is tried, and the refused
        one is left out until the next start. When nothing arrives, the picture was not the reason. Without an
        answer nothing else is tried: the card may be there, and then it would come twice."""
        text, buttons, note = texts.square_card(card), self._square_buttons(card), texts.dare_note(card)
        tried, failed = [], []
        for kind, picture in pictures:
            if picture in tried:
                continue
            tried.append(picture)
            arrived = await self._to_square(Post(self.square_id, message_id, text, buttons, picture, note))
            if arrived is None:
                break
            if arrived != REFUSED:
                if failed:
                    self._refused.update(failed)
                    log.error("Telegram refused a picture of the square (%s); see scripts/banners.py", ", ".join(failed))
                return arrived, picture
            failed.append(kind)
        return None, None

    # ---- taps

    async def square_tap(self, tg_id, name, message_id, data, pictured=False) -> Popup:
        found = _BUTTON.fullmatch(data)
        if not found:
            return Popup(texts.BAD_BUTTON)
        shut = self._kept_out(tg_id)
        if shut:
            return Popup(shut)
        dare_id, act = int(found[1]), found[2]
        self._record("tap", texts.square_act(dare_id, act), tg_id)
        try:
            if act[0] == "n":
                after = self._post_card(self._new_card(tg_id, name, self._affordable(tg_id, int(act[1]))))
                popup = Popup(after=after)
            elif not dares.in_square(self.store, dare_id):
                popup = Popup(texts.DARE_GONE)
            else:
                dares.found(self.store, dare_id, message_id, pictured)
                popup = self._square_act(dare_id, tg_id, name, act)
        except Refused as refused:
            popup = Popup(texts.REFUSED[refused.code])
        if self.journal and popup.text:
            self.journal.write("popup", popup.note or popup.text)
        return popup

    def _square_act(self, dare_id, tg_id, name, act) -> Popup:
        if act == "r":
            if not dares.plays(self.store, dare_id, tg_id):
                raise Refused("square_rival")
            stake = self._affordable(tg_id, dares.card(self.store, dare_id).stake)
            return Popup(after=self._post_card(self._new_card(tg_id, name, stake, again=dare_id)))
        if act == "x":
            dares.cancel(self.store, dare_id, tg_id, self.clock())
            text = texts.SQUARE_CANCELLED
        elif act[0] == "p":
            way, bluff = divmod(int(act[1]), 2)
            dares.pick(self.store, dare_id, tg_id, dares.WAYS[way], not bluff, self.clock())
            text = texts.square_secret(*dares.secret(self.store, dare_id))
        else:
            text = self._dare_act(dare_id, tg_id, name, act)
        return Popup(text, alert=act[0] not in "vx", after=self._show_dare(dare_id), note=self._unspoken(dare_id, act))
