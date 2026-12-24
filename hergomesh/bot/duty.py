"""The screens of the offices, the alarm of a robbery, and the places of other neighborhoods.
A part of `App`."""

import asyncio
import json
import logging

from hergomesh.bot import texts
from hergomesh.bot.messages import Button, Popup
from hergomesh.game import freetext, offices, operations, world
from hergomesh.game.errors import Refused

log = logging.getLogger(__name__)

BUTTONS = {"offices": (), "office": (int,), "guard": (int, int), "places": (), "place": (int,)}
HOODS = 8  # neighborhoods that a job can go to, the liveliest first


class Duty:
    # ---- the offices

    async def _on_offices(self, tap):
        return Popup(after=self._reply(tap.chat_id, *self._offices(tap.player)))

    def _offices(self, player):
        now, hood = self.clock(), self.store.neighborhood(player["neighborhood_id"])
        rows, own = offices.listed(self.store, hood["id"], now), offices.mine(self.store, player["id"], now)
        free = [] if own else [(Button(texts.office_button(role), f"office:{scene_id}"),)
                               for scene_id, _, role, holder in rows if not holder]
        return texts.offices(hood["name"], rows, own, now), (*free, (Button(texts.BUTTON_AGAIN, "jobs"),))

    async def _on_office(self, tap, scene_id):
        player = tap.player
        role = offices.take(self.store, player["id"], scene_id, self.clock())
        hood = self.store.neighborhood(player["neighborhood_id"])
        return Popup(after=self._welcome_to_office(tap, role, hood))

    async def _welcome_to_office(self, tap, role, hood):
        await self._finish(tap.chat_id, tap.message_id, texts.office_taken(role, hood["name"]))
        await self._tell_hood(hood, texts.office_news(tap.player["nickname"], role))

    async def _tell_hood(self, hood, text):
        if hood["chat_id"] is not None and hood["events_on"]:
            await self._send(hood["chat_id"], text, (self._plan_button(),))

    async def _pay_offices(self, now):
        for row in offices.payday(self.store, now):
            if row["dm"]:
                await self._send(row["tg_id"], texts.OFFICE_ENDED, ((Button(texts.BUTTON_OFFICES, "offices"),),))

    # ---- the alarm

    async def _hold(self, tg_id, message_id, held):
        """The plan waits: tell the player, and ask the holder of the office."""
        await self._finish(tg_id, message_id, texts.raid_waits(held.holder["nickname"], held.job.card["who"]["role"]))
        rows = [(Button(texts.guard_button(o["name"], offices.fits(self.store, held.holder["player_id"], o)),
                        f"guard:{held.job.id}:{index}"),) for index, o in enumerate(held.job.card["obstacles"])]
        rows.append((Button(texts.BUTTON_LET_GO, f"guard:{held.job.id}:{offices.NOBODY}"),))
        with self.at(held.holder["tg_id"]):
            asked = await self._send(held.holder["tg_id"], texts.robbery_alarm(held.job.card["title"]), rows)
        if asked is None:  # it did not arrive, so there is nobody to wait for
            offices.let_go(self.store, held.job.id)
            await self._settle(held.job.id)

    async def _on_guard(self, tap, job_id, index):
        off = offices.guard(self.store, job_id, tap.player["id"], index, self.clock())
        return Popup(after=self._guarded(tap, job_id, off))

    async def _guarded(self, tap, job_id, off):
        await self._finish(tap.chat_id, tap.message_id, texts.guard_set(off))
        await self._settle(job_id)

    async def _end_raids(self, now):
        await asyncio.gather(*(self._settle(job_id) for job_id in offices.due(self.store, now)))

    async def _settle(self, job_id):
        """The dice of a plan that waited, for the robber, and then the news for the holder."""
        raid = offices.claim(self.store, job_id, self.clock())
        if not raid:
            return  # another tick, or the tap of the holder, was first
        robber, holder = self.store.player(raid["player_id"]), self.store.player(raid["holder_id"])
        with self.at(robber["tg_id"]):
            result = await self._roll_raid(robber, raid)
        if not result:
            return
        if result.success:
            if result.chase:  # when the chase ends, the loss of the office is told
                await self._tell(holder, texts.RAID_RUNS)
            return
        paid = offices.reward(self.store, holder["id"], self.clock()) if raid["guard"] else 0
        await self._tell(holder, texts.raid_stopped(bool(raid["guard"]), paid))
        with self.at(robber["tg_id"]):
            await self._knock(robber["tg_id"], robber["id"], result, json.loads(raid["data"])["plan"])

    async def _roll_raid(self, robber, raid):
        before = f"{texts.raid_answer(raid['guard'])}\n\n"
        throw = self._thrower(robber["tg_id"], None, self._rolling_words(False, before))
        try:
            result = await freetext.settle(self.store, raid, self.clock, self.rng, throw)
        except Refused as refused:
            await self._send(robber["tg_id"], f"{texts.REFUSED[refused.code]}\n{texts.RAID_BACK}")
            return None
        except Exception:
            log.exception("the plan that waited in job %s failed", raid["job_id"])
            await self._send(robber["tg_id"], f"{texts.WEB_BROKE}\n{texts.RAID_BACK}")
            return None
        if result:
            await self._show_result(robber["tg_id"], None, robber["id"], result)
        return result

    async def _tell(self, player, text):
        if player["dm"]:
            with self.at(player["tg_id"]):
                await self._send(player["tg_id"], text)

    async def _tell_ousted(self, ousted):
        """The holder and the neighborhood hear that the office is free again."""
        await self._tell(self.store.player(ousted["player_id"]), texts.ousted(ousted["role"]))
        await self._tell_hood(self.store.neighborhood(ousted["hood"]), texts.ousted_news(ousted["name"], ousted["role"]))

    # ---- the places of other neighborhoods

    def _other_hoods(self, job):
        here = job.hood or self.store.player(job.player_id)["neighborhood_id"]
        return self.store.all("SELECT * FROM neighborhoods WHERE id!=? ORDER BY active_at DESC, id LIMIT ?", here, HOODS)

    async def _on_places(self, tap):
        job, now = self._open_job(tap.player["id"]), self.clock()
        if not operations.movable(job):
            raise Refused("job_begun")
        rows = []
        for hood in self._other_hoods(job):
            card = offices.card(self.store, job.scene_id, hood["id"], now)
            held = offices.holder(self.store, job.scene_id, hood["id"], now)
            rows.append((Button(texts.place_button(hood["name"], world.reward(card), held and held["nickname"]),
                                f"place:{hood['id']}"),))
        return Popup(after=self._finish(tap.chat_id, tap.message_id, texts.places(job.card["title"]),
                                        (*rows, (Button(texts.BUTTON_CARD, "card"),))))

    async def _on_place(self, tap, hood_id):
        operations.relocate(self.store, tap.player["id"], hood_id, self.clock())
        return self._card_after(tap, texts.MOVED_JOB)
