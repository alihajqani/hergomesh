"""The crew in private chat: the way out of jail, the scout on the card of a job, and the screen. A part of `App`."""

from hergomesh import stats
from hergomesh.bot import texts
from hergomesh.bot.messages import Button, Popup
from hergomesh.game import crew, opening, operations
from hergomesh.game.errors import Refused

BUTTONS = {"crew": (), "crewfree": (), "crewlook": (int, int)}


class Crew:
    def _crew_free_rows(self, player_id):
        """For a prisoner who has somebody to send."""
        now = self.clock()
        has = crew.count(self.store, player_id, now)
        if not has or not crew.jobs_left(self.store, player_id, now):
            return ()
        return ((Button(texts.crew_free_label(has), "crewfree"),),)

    def _crew_look_rows(self, player_id):
        now = self.clock()
        if not crew.may_look(self.store, player_id, now):
            return ()
        job = operations.current(self.store, player_id, now)
        return ((Button(texts.crew_look_label(crew.count(self.store, player_id, now)),
                        f"crewlook:{job.id}:{operations.known(job)}"),),)

    async def _show_crew(self, tg_id, player_id):
        now = self.clock()
        if self.store.player(player_id)["jail_until"] > now:
            rows = self._crew_free_rows(player_id)
        else:  # without a job for the crew, the way to one
            rows = self._crew_look_rows(player_id) or ((Button(texts.KEY_JOBS, "jobs"),),)
        dare = ((Button(texts.BUTTON_DARE_SEND, query=""),),) if self.inline else ()
        await self._send(tg_id, texts.crew_screen(crew.count(self.store, player_id, now),
                                                  crew.jobs_left(self.store, player_id, now)), (*rows, *dare))

    async def _start_crew(self, tg_id, player, is_new):
        """Somebody came from a finished card, maybe for the first time."""
        if opening.fresh(self.store, player["id"]):
            await self._reply(tg_id, texts.arrival(player["nickname"]))
        if is_new:
            stats.invited(self.store)
        await self._show_crew(tg_id, player["id"])

    async def _on_crew(self, tap):
        return Popup(after=self._show_crew(tap.chat_id, tap.player["id"]))

    async def _on_crewfree(self, tap):
        player_id, now = tap.player["id"], self.clock()
        crew.free(self.store, player_id, now)
        return Popup(after=self._send(tap.chat_id, texts.crew_freed(crew.count(self.store, player_id, now)),
                                      ((Button(texts.BUTTON_AGAIN, "jobs"),),)))

    async def _on_crewlook(self, tap, job_id, known):
        player_id, now = tap.player["id"], self.clock()
        if player_id in self.store.busy:  # dice are rolling, or the model reads a plan for this job
            raise Refused("busy")
        lead = crew.look(self.store, player_id, job_id, known, now)
        return self._card_after(tap, texts.crew_looked(lead, crew.count(self.store, player_id, now)))
