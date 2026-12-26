"""The screens of the first minute. A part of `App`."""

from hergomesh.bot import texts
from hergomesh.bot.messages import Button, Popup
from hergomesh.game import opening
from hergomesh.game.errors import Refused

BUTTONS = {"open": (str,)}


class Arrival:
    def _opening_rows(self):
        return tuple((Button(label, f"open:{way}"),) for way, label in texts.OPENING_BUTTONS)

    async def _show_opening(self, tg_id, player, greet=True):
        """The story of a new player; False for who has left it behind."""
        if not opening.begin(self.store, player["id"]):
            return False
        if greet:  # only this message can bring the menu keys
            await self._reply(tg_id, texts.arrival(player["nickname"]))
        rows = self._opening_rows()
        if self.web_url:  # the same story as pictures, for who likes to watch it
            rows = ((Button(texts.BUTTON_INTRO, page=self.web_url),), *rows)
            self._note_person("intro", "offered", tg_id)
        await self._reply(tg_id, texts.OPENING, rows)
        return True

    def _opening_end(self, player_id, story):
        scene_id = opening.next_scene(self.store, player_id)
        button = Button(texts.BUTTON_WEDDING, f"scene:{scene_id}") if scene_id else Button(texts.BUTTON_AGAIN, "jobs")
        return texts.opening_end(story, wedding=bool(scene_id)), ((button,),)

    async def _on_open(self, tap, way):
        player_id = tap.player["id"]
        if way not in (*opening.WAYS, opening.OWN):
            return texts.BAD_BUTTON
        if player_id in self.store.busy:
            raise Refused("busy")
        if not opening.pending(self.store, player_id):
            raise Refused("opening_done")
        if way == opening.OWN:
            return Popup(after=self._reply(tap.chat_id, texts.OPENING_ASK))
        opening.finish(self.store, player_id, way)
        label = dict(texts.OPENING_BUTTONS)[way]
        story = f"{texts.OPENING}\n\n{label}\n\n{texts.OPENING_ENDS[way]}"
        return Popup(after=self._finish(tap.chat_id, tap.message_id, *self._opening_end(player_id, story)))

    async def _opening_text(self, tg_id, player, text):
        """The player wrote what to do with the bag."""
        player_id = player["id"]
        if player_id in self.store.busy:
            await self._reply(tg_id, texts.REFUSED["busy"])
            return
        message_id = await self._send(tg_id, texts.WAITING)
        if message_id is not None:
            self.store.run("INSERT OR REPLACE INTO waiting(player_id, message_id) VALUES(?,?)",
                           player_id, message_id)
        try:
            way, story = await self._wait_with_progress(tg_id, message_id, opening.tell(
                self.store, self.referee, player_id, texts.OPENING, text, self.clock))
        except Refused as refused:
            await self._finish(tg_id, message_id, texts.REFUSED[refused.code], self._escape_rows(player_id))
            return
        finally:
            self.store.run("DELETE FROM waiting WHERE player_id=?", player_id)
        if way == opening.OTHER:
            await self._finish(tg_id, message_id, texts.OPENING_LEFT)
            await self._free_text(tg_id, player, text)
        elif way == opening.REJECTED:
            await self._finish(tg_id, message_id, texts.OPENING_REJECTED, self._opening_rows())
        else:
            await self._finish(tg_id, message_id, *self._opening_end(
                player_id, f"{story}\n{texts.OPENING_KEPT}" if story else texts.OPENING_ENDS[opening.OWN]))
