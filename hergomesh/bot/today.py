"""The screens that are new every day: the plan of the day and the night newspaper. A part of `App`."""

from hergomesh import paper, stats
from hergomesh.bot import texts
from hergomesh.bot.messages import Button, Popup
from hergomesh.game import daily, fights
from hergomesh.game.errors import Refused

BUTTONS = {"daily": (), "pick": (int, int), "undo": (int,), "crack": (int,), "boast": (int,), "paper": (),
           "delivery": ()}
NEWSPAPER_AFTER = 17.5 * 3600  # seconds after midnight UTC


class Today:
    # ---- the plan of the day

    def _board(self, player_id, day, note=""):
        """The text and the buttons of the puzzle, as this player has left it."""
        found = daily.board(self.store, player_id, day)
        text = texts.daily_end(found, daily.crowd(self.store, day), daily.streak(self.store, player_id, day),
                               daily.rank(self.store, player_id, day) if found.solved else 0,
                               daily.solution(found.case)) if found.over else texts.daily_board(found)
        return f"{note}\n\n{text}" if note else text, self._board_rows(player_id, found)

    def _board_rows(self, player_id, found):
        if found.over:
            hood = self.store.neighborhood(self.store.player(player_id)["neighborhood_id"])
            group = ((Button(texts.BUTTON_SHARE, f"boast:{found.day}"),),) if hood["chat_id"] and not found.shared else ()
            return ((Button(texts.BUTTON_BOAST, url=self._share_url(player_id, found)),), *group,
                    (Button(texts.BUTTON_AGAIN, "jobs"),))
        free = [Button(texts.kit_button(thing), f"pick:{found.day}:{i}") for i, thing in enumerate(found.case.kit)
                if i not in found.draft]
        over = (Button(texts.BUTTON_UNDO, f"undo:{found.day}"),) if any(t is not None for t in found.draft) else ()
        if None not in found.draft:
            return ((Button(texts.BUTTON_CRACK, f"crack:{found.day}"),), over)
        return (*(tuple(free[i:i + 2]) for i in range(0, len(free), 2)), *((over,) if over else ()))

    def _share_url(self, player_id, found):
        return texts.share_url(self.bot_username, texts.daily_card(found, daily.streak(self.store, player_id, found.day)))

    async def _show_daily(self, tg_id, player_id, message_id=None, note="", day=None):
        day = daily.today(self.clock()) if day is None else day
        text, rows = self._board(player_id, day, note)
        if not daily.board(self.store, player_id, day).over:
            self._asked[tg_id] = "daily"  # what comes next in writing is a plan for it
        await self._finish(tg_id, message_id, text, rows)

    def _this_day(self, tap, day):
        if day != daily.today(self.clock()):
            raise Refused("daily_old")
        if tap.player["id"] in self.store.busy:
            raise Refused("busy")

    async def _on_daily(self, tap):
        return Popup(after=self._show_daily(tap.chat_id, tap.player["id"]))

    async def _on_pick(self, tap, day, thing):
        self._this_day(tap, day)
        daily.put(self.store, tap.player["id"], day, thing)
        return Popup(after=self._show_daily(tap.chat_id, tap.player["id"], tap.message_id))

    async def _on_undo(self, tap, day):
        self._this_day(tap, day)
        daily.clear(self.store, tap.player["id"], day)
        return Popup(after=self._show_daily(tap.chat_id, tap.player["id"], tap.message_id))

    async def _on_crack(self, tap, day):
        self._this_day(tap, day)
        end = daily.crack(self.store, tap.player["id"], day, self.clock())
        return Popup(after=self._cracked(tap.chat_id, tap.message_id, tap.player["id"], end, day))

    async def _cracked(self, tg_id, message_id, player_id, end, day):
        await self._show_daily(tg_id, player_id, message_id, end.story, day)
        if end.over:  # somebody who came for the puzzle has not seen how the game begins
            await self._show_opening(tg_id, self.store.player(player_id), greet=False)

    async def _daily_text(self, tg_id, player, text):
        """A plan for the puzzle in the player's own words."""
        player_id, day = player["id"], daily.today(self.clock())
        if player_id in self.store.busy:
            await self._reply(tg_id, texts.REFUSED["busy"])
            return
        message_id = await self._send(tg_id, texts.WAITING)
        if message_id is not None:
            self.store.run("INSERT OR REPLACE INTO waiting(player_id, message_id) VALUES(?,?)", player_id, message_id)
        try:
            end = await self._wait_with_progress(
                tg_id, message_id, daily.write(self.store, self.referee, player_id, text, self.clock))
        except Refused as refused:
            await self._show_daily(tg_id, player_id, message_id, texts.REFUSED[refused.code], day)
            return
        finally:
            self.store.run("DELETE FROM waiting WHERE player_id=?", player_id)
        stats.seen(self.store, player_id, self.clock())
        end.story = {"no_model": texts.DAILY_NO_MODEL, "rejected": texts.DAILY_REJECTED,
                     "nothing": texts.DAILY_NOTHING}.get(end.status, end.story)
        await self._cracked(tg_id, message_id, player_id, end, day)

    def _daily_waits(self, player_id):
        """Whether the next text may be a plan for the puzzle: an attack is answered first."""
        return not fights.alarm(self.store, player_id, self.clock())

    async def _on_boast(self, tap, day):
        player_id = tap.player["id"]
        chat_id = daily.share(self.store, player_id, day)
        card = texts.daily_boast(tap.player["nickname"], daily.board(self.store, player_id, day))
        if await self._send(chat_id, card, (self._daily_link(),)) is None:
            daily.unshare(self.store, player_id, day)
            return texts.SEND_FAILED
        return texts.SHARED

    def _daily_link(self):
        return (Button(texts.KEY_DAILY, url=texts.daily_link(self.bot_username)),)

    # ---- the newspaper

    def _paper_rows(self, player_id):
        return ((Button(texts.KEY_DAILY, "daily"),),
                (Button(texts.BUTTON_DELIVERY[paper.wanted(self.store, player_id)], "delivery"),))

    async def _show_paper(self, tg_id, player_id, message_id=None):
        row = paper.last(self.store)
        await self._finish(tg_id, message_id, paper.text(self.store, row) if row else texts.PAPER_NONE,
                           self._paper_rows(player_id))

    async def _on_paper(self, tap):
        return Popup(after=self._show_paper(tap.chat_id, tap.player["id"]))

    async def _on_delivery(self, tap):
        on = paper.toggle(self.store, tap.player["id"])
        return Popup(texts.DELIVERY[on], alert=False,
                     after=self._show_paper(tap.chat_id, tap.player["id"], tap.message_id))

    async def _night_paper(self, now):
        """Print the paper once in the evening, and bring it to everybody who has not got it yet."""
        if now % paper.DAY < NEWSPAPER_AFTER or self._printing or self._offline():
            return
        day = paper.today(now)
        if self.store.meta_get("paper_day") != paper.date(now):
            with self.store.tx():
                self.store.meta_set("paper_day", paper.date(now))
                paper.make(self.store, now)
        if not paper.unsent(self.store, day):
            return
        self._printing = True  # before the model, so the next tick does not repeat it
        try:
            await paper.narrate(self.store, self.referee, day)
            await self._deliver(day, now)
            paper.finish(self.store, day)
        finally:
            self._printing = False

    async def _deliver(self, day, now):
        text = paper.text(self.store, paper.unsent(self.store, day))
        groups = [hood["chat_id"] for hood in self._active_groups(now)]
        for chat_id in [chat for chat in (self.news_channel_id, self.square_id) if chat] + groups:
            if paper.serve(self.store, day, chat_id):
                await self._send(chat_id, text, (self._daily_link(),))
        for tg_id in paper.readers(self.store, day, groups):
            if paper.serve(self.store, day, tg_id):
                await self._send(tg_id, text, self._paper_rows(self.store.player_by_tg(tg_id)["id"]))
