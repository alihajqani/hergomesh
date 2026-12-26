"""The dare on its cards: the inline list, the taps, the edits and the clock. A part of `App`.

The rules are in `game/dares.py`. A card lives in any chat, so nothing here knows a chat id. Telegram
names are on the card only: the journal gets notes and popups, which have none.
"""

import asyncio
import logging
import re

from hergomesh.bot import texts
from hergomesh.bot.messages import Button, Card, Offer, Popup, Row
from hergomesh.game import dares
from hergomesh.game.errors import Refused
from hergomesh.game.rules import normalize

log = logging.getLogger(__name__)

_AGAIN = re.compile(rf"{texts.DARE_AGAIN}\s+(\d{{1,15}})")
_ROW = re.compile(r"([0-9a-f]{12}):([0-8])")  # the hand and the slot
_BUTTON = re.compile(r"d:([0-9a-f]{12}|0):([0-8]):(g[012]|v[01]|f)")  # the same, and what to do
KNOWN = "d:0:0"  # a card that the database has is found by its own id
FORGET_EVERY = 3600


class Dares:
    def _keys(self):
        return texts.KEYS_WITH_DARE if self.inline else texts.KEYS

    async def _show_dare_help(self, tg_id):
        if self.inline:
            await self._send(tg_id, texts.dare_help(self.bot_username), ((Button(texts.BUTTON_DARE_SEND, query=""),),))
        else:
            await self._reply(tg_id, texts.DARE_OFF)

    def _kept_out(self, tg_id):
        """Why this person may not play, or None. Most people on a card are not players."""
        player = self.store.player_by_tg(tg_id)
        return self._shut(player) if player else None

    # ---- the list

    def dare_offer(self, tg_id, name, query, chat_type) -> Offer:
        """The list that opens when somebody writes the name of the bot in a chat."""
        self.inline = True
        if chat_type == "channel":
            return Offer(note=texts.DARE_NO_CHANNEL)
        shut = self._kept_out(tg_id)
        if shut:
            return Offer(note=shut)
        again = _AGAIN.fullmatch(normalize(query))
        hand = dares.offer(self.store, tg_id, name, chat_type, int(again[1]) if again else None, self.clock())
        rows = []
        for row in hand.rows:
            card = dares.preview(self.store, hand, row)
            title, hint = texts.dare_row(row.claim, row.real, hand.targeted)
            rows.append(Row(f"{hand.token}:{row.slot}", title, hint, texts.dare(card),
                            self._dare_buttons(card, f"d:{hand.token}:{row.slot}")))
        return Offer(tuple(rows))

    def _dare_buttons(self, card, key=KNOWN):
        flag = (Button(texts.BUTTON_FLAG, f"{key}:f"),)
        if card.state in ("open", "guarded"):
            guards = tuple(Button(texts.dare_guard_label(way), f"{key}:g{i}") for i, way in enumerate(dares.WAYS))
            votes = (Button(texts.dare_vote_label(True, card.votes[0]), f"{key}:v1"),
                     Button(texts.dare_vote_label(False, card.votes[1]), f"{key}:v0"))
            return (*((guards,) if card.state == "open" else ()), *((votes,) if card.crowd else ()), flag)
        come = ((Button(texts.BUTTON_SQUARE_COME, url=self.square_link),),) if self.square_link else ()
        why = self._crew_row(card)
        if card.state in ("passed", "caught") and card.flagged is None:
            return (Button(texts.BUTTON_REVENGE, query_here=f"{texts.DARE_AGAIN} {card.id}"),), flag, *come, *why
        return (Button(texts.BUTTON_DARE_TOO, query_here=""),), *come, *why

    def _crew_row(self, card):
        """Under every result: what was won is of use in the private chat, also for who does not play in the city yet."""
        over = card.state in ("passed", "caught")
        return ((Button(texts.BUTTON_CREW_WHY, url=texts.crew_link(self.bot_username)),),) if over else ()

    def dare_sent(self, tg_id, inline_id, row_id):
        """Telegram tells which row was tapped, when inline feedback is on."""
        found = _ROW.fullmatch(row_id)
        dare_id = found and dares.played(self.store, inline_id, found[1], int(found[2]), self.clock())
        if dare_id:
            self._record("tap", texts.dare_note(dares.card(self.store, dare_id)), tg_id)

    # ---- taps

    async def dare_tap(self, tg_id, name, inline_id, chat, data) -> Popup:
        found = _BUTTON.fullmatch(data)
        if not found:
            return Popup(texts.DARE_GONE)
        shut = self._kept_out(tg_id)
        if shut:
            return Popup(shut)
        dare_id = dares.played(self.store, inline_id, found[1], int(found[2]), self.clock())
        if dare_id is None:
            return Popup(texts.DARE_GONE)
        dares.tapped(self.store, dare_id, chat)
        act = found[3]
        self._record("tap", texts.dare_act(dare_id, act), tg_id)
        try:
            text = self._dare_act(dare_id, tg_id, name, act)
            note = self._unspoken(dare_id, act)
        except Refused as refused:
            text, note = texts.REFUSED[refused.code], ""
        if self.journal:
            self.journal.write("popup", note or text)
        return Popup(text, alert=act[0] != "v", after=self._show_dare(dare_id), note=note)

    def _unspoken(self, dare_id, act):
        """What the journal gets while a popup is a secret, or "". The owner reads the journal and may play too."""
        return texts.DARE_SECRETS.get(act[0], "") if dares.running(self.store, dare_id) else ""

    def _dare_act(self, dare_id, tg_id, name, act):
        now = self.clock()
        if act == "f":
            dares.flag(self.store, dare_id, tg_id, name, now)
            return texts.DARE_FLAG_UP
        if act[0] == "v":
            dares.vote(self.store, dare_id, dares.person(self.store, tg_id), act == "v1")
            return texts.DARE_VOTED[act == "v1"]
        placed = dares.place(self.store, dare_id, tg_id, name, dares.WAYS[int(act[1])], now)
        card = dares.card(self.store, dare_id)
        if card.state in ("passed", "caught"):
            return texts.dare_popup(card)
        if card.state != "guarded":
            raise Refused("dare_over")
        return (texts.DARE_GUARDED[card.square] if placed else texts.DARE_STILL).format(
            texts.DARE_AT[dares.guard(self.store, dare_id)])

    # ---- the card in the chat

    async def _show_dare(self, dare_id):
        """Bring the card up to date, if it is its turn. Taps and ticks may ask for it at the same time."""
        now = self.clock()
        if dare_id in self._showing or self._offline() or dare_id not in dares.waiting(self.store, now):
            return
        if dares.in_square(self.store, dare_id) and dares.only_votes(self.store, dare_id) and self._square_busy():
            return  # it stays in the list of what waits
        self._showing.add(dare_id)
        dares.showing(self.store, dare_id, now)
        arrived, version = None, 0
        try:
            card = dares.card(self.store, dare_id)
            version = card.version
            arrived = await (self._show_square(card) if card.square else self.out(
                Card(dares.inline_id(self.store, dare_id), texts.dare(card), self._dare_buttons(card),
                     texts.dare_note(card))))
        except Exception:  # one broken card must not stop the others
            log.exception("showing dare %s failed", dare_id)
        finally:
            self._showing.discard(dare_id)
            dares.shown(self.store, dare_id, version, arrived is not None, self.clock())

    async def _tick_dares(self, now):
        if self._offline():
            dares.wait_for_taps(self.store, now)
        for dare_id in dares.due(self.store, now):
            try:
                dares.close(self.store, dare_id, now)
            except Exception:
                log.exception("closing dare %s failed", dare_id)
        if now - self._forgot_at >= FORGET_EVERY:
            self._forgot_at = now
            dares.forget(self.store, now)
        if self._offline():
            return
        await asyncio.gather(*(self._show_dare(dare_id) for dare_id in dares.waiting(self.store, now)))
        for tg_id, dare_id in dares.to_nudge(self.store, now):
            with self.at(tg_id):
                await self._send(tg_id, texts.DARE_YOUR_TURN,
                                 ((Button(texts.BUTTON_REVENGE, query=f"{texts.DARE_AGAIN} {dare_id}"),),))
