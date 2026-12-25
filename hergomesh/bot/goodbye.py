"""What the game knows about a player, and the way to have it deleted. A part of `App`."""

import asyncio
import logging

from hergomesh import digest
from hergomesh.backup import KEPT
from hergomesh.bot import texts
from hergomesh.bot.messages import Button, Popup
from hergomesh.game import leave
from hergomesh.game.rules import fa

log = logging.getLogger(__name__)

BUTTONS = {"privacy": (), "leave": (), "leaveyes": ()}
COMMANDS = ("/privacy", "/forget")


class Goodbye:
    def _shut(self, player):
        """Why this account can do nothing, or None."""
        until = leave.until(self.store, player["id"])
        if until is not None:
            return texts.gone(until - self.clock())
        return texts.REFUSED["banned"] if player["banned"] else None

    async def _show_privacy(self, tg_id):
        await self._send(tg_id, texts.PRIVACY, ((Button(texts.BUTTON_LEAVE, "leave"),),))

    async def _ask_leave(self, tg_id, player):
        await self._send(tg_id, texts.leave_ask(KEPT, bool(player["banned"])),
                         ((Button(texts.BUTTON_LEAVE_YES, "leaveyes"),),))

    async def _on_privacy(self, tap):
        return Popup(after=self._show_privacy(tap.chat_id))

    async def _on_leave(self, tap):
        return Popup(after=self._ask_leave(tap.chat_id, tap.player))

    async def _on_leaveyes(self, tap):
        player_id = tap.player["id"]
        left = leave.go(self.store, player_id, self.clock(), texts.GHOST.format(fa(player_id)), texts.SOMEONE)
        self._asked.pop(tap.chat_id, None)
        return Popup(after=self._say_goodbye(tap.chat_id, tap.message_id, left))

    async def _say_goodbye(self, tg_id, message_id, left):
        for placer, coins in left.refunds:
            with self.at(placer):
                await self._send(placer, texts.BOUNTY_BACK.format(fa(coins)))
        await self._finish(tg_id, message_id, texts.GOODBYE)

    async def _tick_gone(self, now):
        """What is left to do after a goodbye: old messages and the journal. It waits in the database,
        so a restart does not lose it."""
        leave.clear(self.store, now)
        if self._offline() or now < self._erase_at:
            return
        for player_id in leave.unfinished(self.store):
            if player_id in self._erasing:
                continue
            self._erasing.add(player_id)
            try:
                for action_id in leave.posted(self.store, player_id):
                    await self._take_down(action_id)
                if self.journal:
                    await asyncio.to_thread(self.journal.forget, player_id, texts.SOMEONE)
                leave.finished(self.store, player_id)
            except Exception:
                self._erase_at = now + digest.HOUR
                log.exception("erasing what player %s left behind failed", player_id)
            finally:
                self._erasing.discard(player_id)
