"""The screens of an operation: the job card, the gym, the shop, the result and the chase.

A part of `App`. A button changes the message it sits under; a text gets a message of its own,
which first says that the referee is thinking.
"""

import asyncio
import logging
import time

from hergomesh import stats
from hergomesh.bot import texts
from hergomesh.bot.messages import Button, Popup
from hergomesh.game import body, freetext, jail, officer, offices, opening, operations, world
from hergomesh.game.errors import Refused, check_free

log = logging.getLogger(__name__)

BUTTONS = {"scene": (int,), "card": (), "scout": (), "gym": (), "train": (int,), "coach": (int,),
           "shop": (), "item": (int,), "buy": (int,), "grab": (int,), "go": (), "went": (), "run": (),
           "drop": (), "flag": (int,), "early": (int, int), "all": (int, int), "cell": (str,)}
OFFERS = ((1, 2), (3,), (4, 5))  # the tiers of the three scenes on offer


class Screens:
    async def _wait_with_progress(self, chat_id, message_id, work, intervals=(15, 35, 55), thrown=()):
        """Await slow model-backed work while editing one truthful status message.

        No progress percentage is shown because the provider does not expose one. The
        intervals are elapsed seconds and are injectable so this behavior is testable.
        Once `thrown` holds something the answer is there: the message now shows the odds.
        """
        task = asyncio.create_task(work)
        started = time.monotonic()
        try:
            for elapsed in intervals:
                done, _ = await asyncio.wait(
                    {task}, timeout=max(0, elapsed - (time.monotonic() - started)))
                if done:
                    return task.result()
                if message_id is not None and not thrown:
                    seconds = max(1, round(time.monotonic() - started))
                    await self._finish(chat_id, message_id, texts.waiting_for(seconds))
            while True:
                done, _ = await asyncio.wait({task}, timeout=20)
                if done:
                    return task.result()
                if message_id is not None and not thrown:
                    seconds = max(1, round(time.monotonic() - started))
                    await self._finish(chat_id, message_id, texts.waiting_for(seconds))
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    # ---- what is on offer

    def _offered_scenes(self, player_id, luck=None):
        """One small, one middle and one big scene that this player can start."""
        rows = self.store.all(
            "SELECT id, tier, card FROM scenes WHERE hidden=0 AND id NOT IN"
            " (SELECT scene_id FROM jobs WHERE player_id=? AND won=1 AND ends_at>?"
            " UNION ALL SELECT scene_id FROM offices WHERE player_id=? AND until>?) ORDER BY id",
            player_id, self.clock() - operations.REST_SECONDS, player_id, self.clock())
        groups = [[row["id"] for row in rows if row["tier"] in tiers] for tiers in OFFERS]
        promised = opening.next_scene(self.store, player_id)
        if promised:
            groups[0] = [promised]
        hood = self.store.player(player_id)["neighborhood_id"]
        return [(scene_id, offices.card(self.store, scene_id, hood, self.clock()))
                for scene_id in ((luck or self.names).choice(group) for group in groups if group)]

    def _scene_rows(self, offers):
        return [(Button(texts.scene_button(card), f"scene:{scene_id}"),) for scene_id, card in offers]

    async def _no_model(self, tg_id, message_id, player_id, note=None):
        """The model did not answer: keep the job open and explain what can be retried."""
        job = operations.current(self.store, player_id, self.clock())
        if job:
            await self._show_card(tg_id, message_id, job, note or texts.NO_MODEL_STEP)
            return
        offers = self._offered_scenes(player_id)
        await self._finish(tg_id, message_id, f"{texts.NO_MODEL_GOAL}\n{texts.scenes(offers)}",
                           self._scene_rows(offers))

    # ---- the job card

    async def _show_card(self, tg_id, message_id, job, note="", rows=()):
        if job.state == "chase":
            await self._finish(tg_id, message_id, texts.chase(job, self.clock()), self._chase_rows())
            return
        player = self.store.player(job.player_id)
        text = texts.card(job, operations.listed(self.store, job), operations.have(self.store, job),
                          {t["id"]: t["name"] for t in self.store.all("SELECT id, name FROM things")},
                          player["coins"], self.store.energy(player["id"], self.clock()),
                          self.store.neighborhood(job.hood or player["neighborhood_id"])["name"])
        await self._finish(tg_id, message_id, f"{note}\n\n{text}" if note else text, (
            *(row for row in rows if row[0].data != "card"),  # this is the card
            (Button(texts.BUTTON_SCOUT, "scout"), Button(texts.BUTTON_GYM, "gym")),
            *self._crew_look_rows(player["id"]),
            (Button(texts.BUTTON_SHOP, "shop"), Button(texts.BUTTON_GO, "go")),
            *(((Button(texts.BUTTON_PLACES, "places"),),) if operations.movable(job) and self._other_hoods(job) else ()),
            (Button(texts.BUTTON_DROP, "drop"), Button(texts.BUTTON_REPORT_SCENE, f"flag:{job.scene_id}"))), note)

    async def _show_open(self, tg_id, message_id, player_id, note="", rows=()):
        """The card after a wait for the model or the dice. The player may have dropped the job
        meanwhile with a button; then what happened is told, and that there is no job any more."""
        job = operations.current(self.store, player_id, self.clock())
        if job:
            await self._show_card(tg_id, message_id, job, note, rows)
            return
        gone = texts.REFUSED["no_job"]
        await self._finish(tg_id, message_id, f"{note}\n\n{gone}" if note else gone,
                           (*rows, (Button(texts.BUTTON_AGAIN, "jobs"),)), note)

    def _chase_rows(self):
        return ((Button(texts.BUTTON_RUN, "run"),),)

    def _job(self, player_id):
        job = operations.current(self.store, player_id, self.clock())
        if not job:
            raise Refused("no_job")
        return job

    def _card_after(self, tap, note=""):
        """Show the card in the message that was tapped, in jail with the ways out of it."""
        return Popup(after=self._show_card(tap.chat_id, tap.message_id, self._job(tap.player["id"]),
                                           note, self._escape_rows(tap.player["id"])))

    async def _on_scene(self, tap, scene_id):
        first = not self.store.one("SELECT 1 FROM jobs WHERE player_id=?", tap.player["id"])
        operations.start(self.store, tap.player["id"], scene_id, self.clock())
        jailed = tap.player["jail_until"] > self.clock()
        return self._card_after(tap, texts.CELL_CARD if jailed else texts.FIRST_CARD if first else "")

    async def _on_card(self, tap):
        return self._card_after(tap)

    async def _on_scout(self, tap):
        player_id = tap.player["id"]
        odds = operations.scout_odds(self.store, player_id, self.clock())
        return self._lucky(tap, odds, lambda dice: texts.scouted(
            operations.scout(self.store, player_id, self.clock(), self.rng, dice=dice)), mission="scout")

    def _lucky(self, tap, odds, act, mission=None):
        """A step that needs luck: the card turns into the odds, the dice fall under it, and the
        card comes again below them. `act` is given the dice and returns the note of the step."""
        player_id = tap.player["id"]
        if player_id in self.store.busy:
            raise Refused("busy")

        async def roll():
            throw = self._thrower(tap.chat_id, tap.message_id, texts.step_rolling)
            try:
                note = act(await freetext.throw_dice(self.store, player_id, throw, odds))
                if mission:
                    self._daily_progress(player_id, mission)
            except Refused as refused:
                await self._send(tap.chat_id, texts.REFUSED[refused.code], ((Button(texts.BUTTON_CARD, "card"),),))
                return
            jailed = self.store.player(player_id)["jail_until"] > self.clock()
            await self._show_open(tap.chat_id, None, player_id, self._with_officer(player_id, note),
                                  self._escape_rows(player_id) if jailed else ())
        return Popup(after=roll())

    async def _on_drop(self, tap):
        operations.drop(self.store, tap.player["id"], self.clock())
        return Popup(after=self._finish(tap.chat_id, tap.message_id, texts.DROPPED,
                                        ((Button(texts.BUTTON_AGAIN, "jobs"),),)))

    async def _on_flag(self, tap, scene_id):
        scene = world.scene(self.store, scene_id)
        if not scene:
            raise Refused("unknown_scene")
        first = not self.store.one("SELECT 1 FROM scene_reports WHERE scene_id=?", scene_id)
        world.report_scene(self.store, scene_id, tap.player["id"])
        if first and self.owner_id:
            await self._send(self.owner_id, texts.scene_report(scene_id, world.card(self.store, scene_id)))
        return texts.REPORTED

    # ---- the cell

    def _plan_rows(self, player_id):
        """A prisoner can always look at a card: the open one, or a new one."""
        job = operations.current(self.store, player_id, self.clock())
        return ((Button(texts.BUTTON_CARD, "card") if job else Button(texts.BUTTON_CELL_PLAN, "cell:plan"),),)

    def _cell_rows(self, player_id):
        """What a prisoner can still do in this stay."""
        now = self.clock()
        if not jail.may(self.store, player_id, now):
            return ()
        job = operations.current(self.store, player_id, now)
        talk = (Button(texts.BUTTON_CELL_TALK, "cell:talk"),) if job and job.state == "open" else ()
        return ((*talk, Button(texts.BUTTON_CELL_TRAIN, "cell:train")),)

    async def _on_cell(self, tap, what):
        player_id, now = tap.player["id"], self.clock()
        if what == "talk":
            text = texts.cell_talk(jail.talk(self.store, player_id, now))
        elif what == "train":
            text = texts.cell_train(jail.train(self.store, player_id, now))
            self._daily_progress(player_id, "train")
        elif what == "plan":
            if tap.player["jail_until"] <= now:
                raise Refused("free")
            offers = self._offered_scenes(player_id)
            return Popup(after=self._reply(tap.chat_id, f"{texts.CELL_PLAN}\n\n{texts.scenes(offers)}",
                                           self._scene_rows(offers)))
        else:
            return texts.BAD_BUTTON
        return Popup(after=self._reply(tap.chat_id, text, self._escape_rows(player_id)))

    # ---- the gym

    def _gym(self, player_id, note=""):
        now = self.clock()
        known = {row["id"]: row for row in body.skills(self.store, player_id)}
        job = operations.current(self.store, player_id, now)
        for index in job.seen if job else ():
            for solution in job.card["obstacles"][index]["solutions"]:
                if solution["type"] == "skill":
                    known.setdefault(solution["id"], {
                        "id": solution["id"], "name": world.thing(self.store, solution["id"])["name"],
                        "level": 0, "progress": 0})
        rows = []
        for row in known.values():
            if row["level"] < body.TOP_LEVEL:
                cost = body.COACH_COST * (row["level"] + 1)
                rows.append((Button(texts.train_button(row["name"]), f"train:{row['id']}"),
                             Button(texts.coach_button(cost), f"coach:{row['id']}")))
        if job:
            rows.append((Button(texts.BUTTON_CARD, "card"),))
        return texts.gym(list(known.values()), note), rows

    def _gym_after(self, tap, note=""):
        return Popup(after=self._finish(tap.chat_id, tap.message_id, *self._gym(tap.player["id"], note)))

    async def _on_gym(self, tap):
        return self._gym_after(tap)

    async def _on_train(self, tap, thing_id):
        result = body.train(self.store, tap.player["id"], thing_id, self.clock())
        operations.touch(self.store, tap.player["id"], self.clock())
        self._daily_progress(tap.player["id"], "train")
        return self._gym_after(tap, texts.trained(world.thing(self.store, thing_id)["name"], result))

    async def _on_coach(self, tap, thing_id):
        level = body.coach(self.store, tap.player["id"], thing_id, self.clock())
        operations.touch(self.store, tap.player["id"], self.clock())
        return self._gym_after(tap, texts.coached(world.thing(self.store, thing_id)["name"], level))

    # ---- the shop

    def _open_job(self, player_id):
        job = self._job(player_id)
        if job.state == "chase":
            raise Refused("in_chase")
        if offices.raid(self.store, job.id):
            raise Refused("in_raid")
        return job

    async def _on_shop(self, tap):
        job = self._open_job(tap.player["id"])
        owned, hinted = operations.have(self.store, job), set()
        for hint in job.hints:
            obstacle, place = map(int, hint.split("."))
            hinted.add(job.card["obstacles"][obstacle]["solutions"][place]["id"])
        rows = [(Button(texts.item_button(operations.named(job, thing), f"t{thing['id']}" in owned, thing["id"] in hinted),
                        f"item:{thing['id']}"),) for thing in operations.shelf(self.store, job)]
        rows.append((Button(texts.BUTTON_CARD, "card"),))
        return Popup(after=self._finish(tap.chat_id, tap.message_id,
                                        texts.shop(self.store.player(job.player_id)["coins"]), rows))

    def _offer(self, thing, player_id, back=None, note=""):
        """A thing with its price, and the buttons to buy it, get it free, or go back."""
        coins = self.store.player(player_id)["coins"]
        choices = []
        if coins >= world.COSTS[thing["cost"]]:
            choices.append(Button(texts.buy_button(thing), f"buy:{thing['id']}"))
        if thing["type"] == "tool":
            choices.append(Button(texts.BUTTON_GRAB, f"grab:{thing['id']}"))
        text = texts.item(thing, coins)
        rows = (tuple(choices),) if choices else ()
        return (f"{note}\n\n{text}" if note else text,
                (*rows, (back or Button(texts.BUTTON_CARD, "card"),)))

    async def _on_item(self, tap, thing_id):
        job = self._open_job(tap.player["id"])
        thing = world.thing(self.store, thing_id)
        if not thing or thing["type"] == "skill":
            raise Refused("unknown_thing")
        return Popup(after=self._finish(tap.chat_id, tap.message_id, *self._offer(
            operations.named(job, thing), job.player_id, Button(texts.BUTTON_BACK, "shop"))))

    async def _on_buy(self, tap, thing_id):
        thing = operations.buy(self.store, tap.player["id"], thing_id, self.clock())
        return self._card_after(tap, texts.bought(thing))

    async def _on_grab(self, tap, thing_id):
        player_id = tap.player["id"]
        odds = operations.grab_odds(self.store, player_id, thing_id, self.clock())
        return self._lucky(tap, odds, lambda dice: texts.grabbed(
            operations.named(self._job(player_id), world.thing(self.store, thing_id)),
            operations.grab(self.store, player_id, thing_id, self.clock(), self.rng, dice=dice)))

    # ---- the big moment

    async def _on_go(self, tap):
        job = self._open_job(tap.player["id"])
        check_free(self.store.player(job.player_id), self.clock())
        self._asked[tap.chat_id] = "go"
        return Popup(after=self._finish(tap.chat_id, tap.message_id, texts.ask_go(
            job, operations.listed(self.store, job), operations.have(self.store, job)), (
            (Button(texts.BUTTON_WENT, "went"),), (Button(texts.BUTTON_CARD, "card"),))))

    async def _on_early(self, tap, job_id, number):
        """Carry out the plan that the player sent as a step."""
        player_id = tap.player["id"]
        if player_id in self.store.busy:
            raise Refused("busy")
        text = operations.early_plan(self.store, player_id, job_id, number, self.clock())
        return Popup(after=self._free_text(tap.chat_id, tap.player, text, final=True))

    async def _on_all(self, tap, job_id, number):
        """Carry out the several moves that the player wrote in one text."""
        player_id = tap.player["id"]
        if player_id in self.store.busy:
            raise Refused("busy")
        job = self._open_job(player_id)
        check_free(self.store.player(player_id), self.clock())
        if (job.id, job.lists) != (job_id, number) or not job.todo:
            raise Refused("old_plan")
        return Popup(after=self._do_all(tap.chat_id, player_id, job_id, number))

    async def _do_all(self, tg_id, player_id, job_id, number):
        try:
            done = await freetext.do_all(self.store, player_id, job_id, number, self.clock, self.rng,
                                         self._thrower(tg_id, None, texts.step_rolling))
        except Refused as refused:
            await self._send(tg_id, texts.REFUSED[refused.code])
            return
        for reply in done:
            if reply.move in ("scout", "train") and reply.status == "stepped":
                self._daily_progress(player_id, reply.move)
        jailed = self.store.player(player_id)["jail_until"] > self.clock()
        note = self._with_officer(player_id, "\n\n".join(map(texts.reply_note, done)))
        await self._show_open(tg_id, None, player_id, note,
                              self._escape_rows(player_id) if jailed else ())

    async def _knock(self, tg_id, player_id, result, plan):
        """After a loss somebody from the story may write, some seconds later."""
        if result.success:
            return
        knock = await freetext.door(self.store, self.referee, player_id, result, plan, self.clock)
        if knock:
            await self._send(tg_id, texts.door(knock), ((Button(texts.BUTTON_CARD, "card"),),))

    async def _on_went(self, tap):
        player_id = tap.player["id"]
        if player_id in self.store.busy:
            raise Refused("busy")
        self._open_job(player_id)
        return Popup(after=self._play(tap.chat_id, player_id, lambda throw: freetext.by_hand(
            self.store, player_id, self.clock, self.rng, throw)))

    async def _on_run(self, tap):
        player_id = tap.player["id"]
        job = self._job(player_id)
        if player_id in self.store.busy:
            raise Refused("busy")
        return Popup(after=self._play(tap.chat_id, player_id, lambda throw: freetext.run(
            self.store, job, self.clock, self.rng, throw), fleeing=True))

    def _rolling_words(self, fleeing, before=""):
        """The text above the dice of a final plan or of a flight."""
        words = texts.flee_rolling if fleeing else texts.operation_rolling
        return lambda odds: f"{before}{words(odds)}"

    async def _play(self, tg_id, player_id, play, fleeing=False, before=""):
        """Roll the dice of a plan or a flight in new messages, then show what happened."""
        try:
            result = await play(self._thrower(tg_id, None, self._rolling_words(fleeing, before)))
        except Refused as refused:
            await self._send(tg_id, texts.REFUSED[refused.code])
            return
        if isinstance(result, freetext.Held):
            await self._hold(tg_id, None, result)
            return
        await self._show_result(tg_id, None, player_id, result, fleeing)
        if not fleeing:
            await self._knock(tg_id, player_id, result, "")

    async def _show_result(self, tg_id, message_id, player_id, result, fleeing=False):
        """What happened, under the dice."""
        await self._finish(tg_id, message_id, *self._result(player_id, result, fleeing))
        if not fleeing and result.action_id:
            self._daily_progress(player_id, "play")
        if result.action_id:
            await self._after_plan(player_id, result)
        if result.ousted:
            await self._tell_ousted(result.ousted)
        if result.freed:
            await self._tell_freed(player_id, result.freed)

    def _result(self, player_id, result, fleeing):
        """The text and the buttons of a result."""
        text = texts.flee_result(result) if fleeing else texts.operation_result(result)
        if result.chase:
            about = officer.about(self.store, player_id, self.clock())
            return f"{text}\n{texts.officer_chase(about)}", self._chase_rows()
        if result.case:
            text = f"{text}\n\n{texts.case_opened(self.store.event(result.case)['ends_at'])}"
        text = self._with_officer(player_id, text)
        back = () if result.success else ((Button(texts.BUTTON_CARD, "card"),),)
        return text, (*self._escape_rows(player_id), *back, *self._story_buttons(player_id, result.action_id))

    async def _end_chases(self, now):
        """Players who did not answer in time run without a plan."""
        for row in operations.overdue(self.store, now):
            if row["player_id"] in self.store.busy:
                continue  # the referee is reading the answer
            player = self.store.player(row["player_id"])
            job = operations.current(self.store, player["id"], now)
            if not job or job.id != row["id"]:
                continue  # another tick got here while this one was sending
            await self._play(player["tg_id"], player["id"], lambda throw: freetext.run(
                self.store, job, self.clock, self.rng, throw), fleeing=True, before=f"{texts.TOO_LATE}\n\n")

    def _cost(self, move):
        """What a move of a list costs in coins, by the price of the city."""
        if move["move"] != "buy":
            return 0
        known = world.find_thing(self.store, move["thing"]["type"], move["thing"]["name"])
        return world.COSTS[known["cost"] if known else move["thing"]["cost"]]

    # ---- free text

    async def _free_text(self, tg_id, player, text, final=False):
        """A text in private chat belongs to the chase, then to the open job, then it is a goal."""
        player_id = player["id"]
        if player_id in self.store.busy:
            await self._reply(tg_id, texts.REFUSED["busy"])
            return
        job = operations.current(self.store, player_id, self.clock())
        fleeing = job is not None and job.state == "chase"
        how = (freetext.escape if fleeing else freetext.final if final else
               freetext.step if job else freetext.goal)
        message_id = await self._send(tg_id, texts.WAITING)
        if message_id is not None:
            self.store.run("INSERT OR REPLACE INTO waiting(player_id, message_id) VALUES(?,?)",
                           player_id, message_id)
        thrown = []
        words = texts.step_rolling if how is freetext.step else self._rolling_words(fleeing)
        options = {} if how is freetext.goal else {"throw": self._thrower(tg_id, message_id, words, thrown)}
        try:
            reply = await self._wait_with_progress(
                tg_id, message_id,
                how(self.store, self.referee, player_id, text, self.clock, self.rng, **options),
                thrown=thrown)
        except Refused as refused:
            await self._finish(tg_id, None if thrown else message_id, texts.REFUSED[refused.code],
                               self._escape_rows(player_id))
            return
        finally:
            self.store.run("DELETE FROM waiting WHERE player_id=?", player_id)
        if thrown:
            message_id = None  # the rest comes under the dice
        stats.seen(self.store, player_id, self.clock())
        if isinstance(reply.result, freetext.Held):
            await self._hold(tg_id, message_id, reply.result)
        elif reply.status == "done":
            await self._show_result(tg_id, message_id, player_id, reply.result, fleeing)
            if not fleeing:
                await self._knock(tg_id, player_id, reply.result, text)
        elif reply.status == "several":
            costs = [self._cost(move) for move in reply.moves]
            for move in reply.moves:
                place = move["obstacle"]
                move["about"] = reply.job.card["obstacles"][place]["name"] if place is not None else ""
            await self._finish(tg_id, message_id, texts.several(
                reply.moves, costs, self.store.player(player_id)["coins"]), (
                (Button(texts.BUTTON_ALL, f"all:{reply.job.id}:{reply.job.lists}"),),
                (Button(texts.BUTTON_CARD, "card"),)))
        elif reply.status == "no_model":
            note = texts.NO_MODEL_FINAL if final and not fleeing else None
            await self._no_model(tg_id, message_id, player_id, note)
        elif reply.status == "rejected":
            await self._finish(tg_id, message_id, texts.CHASE_REJECTED if fleeing else texts.REJECTED,
                               self._chase_rows() if fleeing else
                               ((Button(texts.BUTTON_CARD, "card"),),) if job else ())
        elif reply.status == "unclear":
            await self._show_open(tg_id, message_id, player_id, texts.UNCLEAR)
        elif reply.status == "early":
            await self._finish(tg_id, message_id, texts.EARLY_PLAN, (
                (Button(texts.BUTTON_EARLY, f"early:{reply.job.id}:{reply.job.plans}"),),))
        elif reply.status == "long_plan":
            await self._finish(tg_id, message_id, texts.LONG_PLAN, ((Button(texts.BUTTON_CARD, "card"),),))
        elif reply.status == "offer":
            await self._finish(tg_id, message_id, *self._offer(reply.thing, player_id, note=reply.text))
        elif reply.status == "chat":
            await self._finish(tg_id, message_id, reply.text or texts.HELP,
                               ((Button(texts.BUTTON_GO, "go"), Button(texts.BUTTON_CARD, "card")),) if job else
                               ((Button(texts.BUTTON_AGAIN, "jobs"),),))
        else:
            jailed = reply.step is not None and reply.step.jailed
            await self._show_open(tg_id, message_id, player_id,
                                  self._with_officer(player_id, texts.reply_note(reply)),
                                  self._escape_rows(player_id) if jailed else ())
