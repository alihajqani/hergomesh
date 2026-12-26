"""The behavior report for the owner, once a day and on command. A part of `App`."""

import asyncio
import logging
import time

from hergomesh import behavior, behavior_pdf
from hergomesh.bot import texts
from hergomesh.bot.messages import Document

log = logging.getLogger(__name__)

DAY = 86400
SEND_AT = 5.5 * 3600  # after the game's day has started: 09:00 in Tehran
TRY_AGAIN = 3600
MOST_DAYS = 30


class Behavior:
    async def _daily_behavior(self, now):
        """About the game day before. It counts as sent only when it has arrived."""
        if not (self.journal and self.owner_id) or self._offline():
            return
        day = int(now // DAY)
        if now - day * DAY < SEND_AT or int(self.store.meta_get("behavior_day") or -1) >= day - 1:
            return
        if now - self._behavior_at < TRY_AGAIN:
            return
        self._behavior_at = now  # before the first wait, so the next tick does not repeat it
        if await self._send_behavior((day - 1) * DAY, day * DAY) is not False:
            self.store.meta_set("behavior_day", day - 1)
        elif self._behavior_failed != day:  # once a day is enough to hear about it
            self._behavior_failed = day
            self.journal.alarm("the behavior report did not arrive; it is tried again every hour")

    async def _ask_behavior(self, tg_id, arg):
        days = min(max(int(arg), 1), MOST_DAYS) if arg.isdecimal() and len(arg) < 6 else 1
        now = self.clock()
        sent = await self._send_behavior(now - days * DAY, now + 1)
        if not sent:
            await self._reply(tg_id, texts.BEHAVIOR_EMPTY if sent is None else texts.BEHAVIOR_FAILED)

    async def _send_behavior(self, since, until):
        """True: it arrived. False: it did not. None: no player did anything, so there is no file."""
        born = {row["id"]: row["created_at"] for row in self.store.all("SELECT id, created_at FROM players")}

        def build():
            found = behavior.study(self.journal.read(since, until), born, since, until)
            return behavior_pdf.draw(found) if found.players else None

        try:
            data = await asyncio.to_thread(build)
        except Exception:
            log.exception("the behavior report could not be made")
            return False
        if data is None:
            return None
        name = f"behavior-{time.strftime('%Y-%m-%d', time.gmtime(since))}.pdf"
        # Through the gateway only a small request arrives, so Telegram fetches the file from the web app.
        url = self.share(name, data) if self.share else None
        sent = await self._direct(Document(self.owner_id, name, data, texts.BEHAVIOR_CAPTION, url))
        return sent is not None
