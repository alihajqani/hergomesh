"""The screens of "who did it?", in the group, in private and on the page. A part of `App`.

The rules are in `game/whodunit.py`. An open case is an event, so posting, counting and moving it to
another chat work as for a trial.
"""

from hergomesh import news
from hergomesh.bot import texts
from hergomesh.bot.messages import Button, Popup
from hergomesh.game import officer, whodunit

BUTTONS = {"case": (), "ask": (int, int), "accuse": (int, int), "own": (int,)}
PRIVATE = ("case", "own")
AGAIN = 60  # seconds before a case that did not arrive is sent again
SHOWN = 3  # open cases in one answer


class Detective:
    def _with_officer(self, player_id, text):
        """The text, and what the officer has to say about what just happened."""
        word = officer.word(self.store, player_id, self.clock())
        return f"{text}\n\n{texts.officer_word(word)}" if word else text

    # ---- the case

    def _case_view(self, event_id, data):
        event = self.store.event(event_id)
        names = [self._nick(player_id) for player_id in data["suspects"]]
        rows = [(Button(texts.ask_button(name), f"ask:{event_id}:{i}"), Button(texts.accuse_button(name), f"accuse:{event_id}:{i}"))
                for i, name in enumerate(names)]
        hood = self.store.neighborhood(event["neighborhood_id"])["name"]
        return texts.case(data, hood, names, whodunit.accusations(self.store, event_id), event["ends_at"]), rows

    async def _show_cases(self, tg_id, player):
        found = whodunit.visible(self.store, player, self.clock())[:SHOWN]
        for event_id in found:
            await self._send(tg_id, *self._view(event_id))
        if not found:
            await self._reply(tg_id, texts.CASE_NONE)

    async def _on_case(self, tap):
        return Popup(after=self._show_cases(tap.chat_id, tap.player))

    def _case_hood(self, tap):
        """In private and on the page there is no group around: the own neighborhood counts."""
        return tap.neighborhood_id or tap.player["neighborhood_id"]

    async def _on_ask(self, tap, event_id, index):
        suspect, number, clue, fits, repeated = whodunit.ask(
            self.store, event_id, tap.player["id"], index, self.clock(), self._case_hood(tap))
        return texts.testimony(self._nick(suspect), number, clue, fits, repeated)

    async def _on_accuse(self, tap, event_id, index):
        suspect = whodunit.accuse(self.store, event_id, tap.player["id"], index, self.clock(), self._case_hood(tap))
        self._dirty.add(event_id)  # the next tick counts it in the message of the group
        return texts.ACCUSED.format(self._nick(suspect))

    async def _on_own(self, tap, event_id):
        return await self._own_up(tap.player, event_id)

    async def _own_up(self, player, event_id):
        """The thief tells the neighborhood that was robbed."""
        data = whodunit.own(self.store, event_id, player["id"])
        chat_id = self.store.neighborhood(data["hood"])["chat_id"]
        if news.is_hidden(self.store, data["action"]):
            return texts.STORY_HIDDEN
        if chat_id is not None and await self._publish(
                chat_id, data["action"], texts.owned_up(player["nickname"], data["title"], self._story(data["action"])),
                self._again_row()) is None:
            whodunit.hush(self.store, event_id)
            return texts.SEND_FAILED
        return texts.OWNED

    def _story(self, action_id):
        return self.store.one("SELECT story FROM actions WHERE id=?", action_id)["story"]

    # ---- the clock

    async def _tell_cases(self, now):
        """Bring new cases to their group and to the suspects. This also catches up after a restart."""
        if self._offline():
            return
        for event in whodunit.untold(self.store, now):
            if now - self._told_cases.get(event["id"], float("-inf")) < AGAIN:
                continue  # it is on its way, or it did not arrive a moment ago
            self._told_cases[event["id"]] = now
            posted = self.store.event_data(event["id"]).get("messages")
            if event["chat_id"] is not None and not posted and not await self._post_event(event["id"], event["chat_id"]):
                continue
            innocent = whodunit.to_tell(self.store, event["id"], now)
            self.store.update_event_data(event["id"], told=True)  # before the messages, so nobody hears it twice
            self._told_cases.pop(event["id"], None)
            title = self.store.event_data(event["id"])["title"]
            for player in innocent:
                with self.at(player["tg_id"]):
                    await self._send(player["tg_id"], texts.CASE_NAMED.format(title),
                                     ((Button(texts.BUTTON_CASES, "case"),),))

    async def _close_case(self, event_id, now):
        if self._offline():
            return  # nobody would hear the end; it waits, and nobody can accuse any more
        event = self.store.event(event_id)
        result = whodunit.resolve(self.store, event_id, now)
        if not result:
            return
        nick = self._nick(result.thief)
        text = texts.case_end(result, nick, result.blamed and self._nick(result.blamed),
                              [self._nick(player_id) for player_id in result.right])
        told = result.kind == "caught" and not news.is_hidden(self.store, result.action)
        if told:
            text = f"{text}\n\n{self._story(result.action)}"
        chat_id = self.store.neighborhood(event["neighborhood_id"])["chat_id"]
        await self._end_event(event_id, texts.CASE_OVER.format(result.title))
        if chat_id is not None:
            await (self._publish(chat_id, result.action, text, self._again_row()) if told
                   else self._send(chat_id, text, (self._again_row(),)))
        else:  # without a group, those who took part hear it in private
            for player_id in result.accusers:
                await self._tell(self.store.player(player_id), text)
        await self._tell_thief(event_id, result)
        coins = self.store.one("SELECT delta FROM actions WHERE id=?", result.action)["delta"]
        if told and self.news_channel_id and coins >= self.BIG_STORY:
            await self._publish(self.news_channel_id, result.action, self._story(result.action))

    async def _tell_thief(self, event_id, result):
        thief = self.store.player(result.thief)
        if result.kind == "cancelled" or not thief["dm"]:
            return
        text = self._with_officer(thief["id"], texts.case_for_thief(result))
        rows = () if result.kind == "caught" else ((Button(texts.BUTTON_OWN, f"own:{event_id}"),),)
        with self.at(thief["tg_id"]):
            await self._send(thief["tg_id"], text, rows)
