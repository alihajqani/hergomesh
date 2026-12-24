"""The screens of an attack on another player, its answer, the pursuit, the standing guard, and
helping a friend out of jail. A part of `App`."""

import asyncio
import logging

from hergomesh import stats
from hergomesh.bot import texts
from hergomesh.bot.messages import Button, Popup
from hergomesh.game import body, fights, freetext, operations, seeds, watch, world
from hergomesh.game.errors import Refused
from hergomesh.game.rules import clean_text

log = logging.getLogger(__name__)

BUTTONS = {"fight": (int,), "attack": (int, str), "study": (int,), "face": (int, str), "pursue": (int,),
           "free": (int,), "watch": (), "post": (int,), "quiet": ()}


class Fights:
    # ---- before the attack

    async def _on_fight(self, tap, player_id):
        return Popup(after=self._reply(tap.chat_id, *self._fight_menu(tap.player["id"], self._person(player_id))))

    def _fight_menu(self, player_id, target, note=""):
        away = fights.is_away(target, self.clock())
        offers = [(kind, fights.strength(self.store, player_id, target["id"], kind))
                  for kind in seeds.FIGHTS if not away or kind == "burglary"]
        weak = fights.known(self.store, player_id, target["id"])
        rows = [(Button(texts.fight_button(kind, points), f"attack:{target['id']}:{kind}"),) for kind, points in offers]
        if not weak:
            rows.append((Button(texts.BUTTON_STUDY, f"study:{target['id']}"),))
        text = texts.fight_menu(target, offers, weak, away)
        return f"{note}\n\n{text}" if note else text, rows

    async def _on_study(self, tap, target_id):
        player_id, target = tap.player["id"], self._person(target_id)
        odds = fights.study_odds(self.store, player_id, target_id, self.clock())
        if player_id in self.store.busy:
            raise Refused("busy")
        return Popup(after=self._study(tap.chat_id, player_id, target, odds))

    async def _study(self, tg_id, player_id, target, odds):
        try:
            dice = await freetext.throw_dice(self.store, player_id, self._thrower(tg_id, None, texts.study_rolling), odds)
            result = fights.study(self.store, player_id, target["id"], self.clock(), self.rng, dice)
        except Refused as refused:
            await self._send(tg_id, texts.REFUSED[refused.code])
            return
        note = texts.studied(target["nickname"], result)
        if result.penalty:
            await self._send(tg_id, note, self._escape_rows(player_id))
            return
        await self._send(tg_id, *self._fight_menu(player_id, target, note))

    # ---- the attack

    async def _on_attack(self, tap, target_id, kind):
        target = self._person(target_id)
        fights.check(self.store, tap.player["id"], self.clock(), kind, target_id)
        endings = fights.ready_endings(kind, tap.player["nickname"], target["nickname"])
        fight_id = fights.begin(self.store, tap.player["id"], target_id, kind, endings, 3, self.clock())
        return Popup(after=self._struck(tap.chat_id, tap.message_id, fight_id))

    async def _attack_text(self, tg_id, player, text):
        """An attack in the player's own words, with the other one named after '#'."""
        text = clean_text(text)
        try:
            target = fights.check(self.store, player["id"], self.clock(), text=text)
        except Refused as refused:
            await self._reply(tg_id, texts.REFUSED[refused.code], self._escape_rows(player["id"]))
            return
        if fights.is_away(target, self.clock()):  # to help or to rob: the buttons ask
            await self._reply(tg_id, *self._person_card(target))
            return
        judged = await self._judged(tg_id, player, text, target["nickname"])
        if not judged:
            return
        message_id, verdict = judged
        try:
            if not verdict.allowed:
                body.spend_energy(self.store, player["id"], fights.COST, self.clock())
                await self._finish(tg_id, message_id, texts.REJECTED)
                return
            fight_id = fights.begin(self.store, player["id"], target["id"], fights.OF_PLAN[verdict.kind],
                                    (verdict.success_text, verdict.fail_text), verdict.layer, self.clock(), written=True)
        except Refused as refused:
            await self._finish(tg_id, message_id, texts.REFUSED[refused.code], self._escape_rows(player["id"]))
            return
        await self._struck(tg_id, message_id, fight_id)

    async def _judged(self, tg_id, player, text, other):
        """What the referee makes of a text about another player: the waiting message and the
        verdict, or None when the player has to wait for something else first."""
        player_id = player["id"]
        if player_id in self.store.busy:
            await self._reply(tg_id, texts.REFUSED["busy"])
            return None
        with freetext.busy(self.store, player_id):
            message_id = await self._send(tg_id, texts.WAITING)
            if message_id is not None:
                self.store.run("INSERT OR REPLACE INTO waiting(player_id, message_id) VALUES(?,?)", player_id, message_id)
            try:
                verdict = await self._wait_with_progress(
                    tg_id, message_id, self.referee.judge(text, player["nickname"], other))
            finally:
                self.store.run("DELETE FROM waiting WHERE player_id=?", player_id)
        stats.seen(self.store, player_id, self.clock())
        return message_id, verdict

    async def _struck(self, tg_id, message_id, fight_id):
        """The attack is paid: ask the other one, or let the dice fall when nobody can answer."""
        fight = fights.get(self.store, fight_id)
        attacker, target = self.store.player(fight["attacker_id"]), self.store.player(fight["target_id"])
        waits = fight["state"] == "wait"
        await self._finish(tg_id, message_id, texts.struck(target["nickname"], waits))
        if waits:
            with self.at(target["tg_id"]):
                asked = await self._send(target["tg_id"], *self._fight_alarm(fight, attacker))
            if asked is not None:
                return
            fights.let_guard(self.store, fight_id)  # it did not arrive, so there is nobody to wait for
        await self._settle_fight(fight_id)

    def _fight_alarm(self, fight, attacker):
        kind = fight["kind"]
        sides = {way: fights.defence(self.store, fight["target_id"], kind, way) for way in ("stand", "run")}
        return texts.fight_alarm(attacker["nickname"], kind, sides), self._face_rows(fight)

    def _face_rows(self, fight):
        return tuple((Button(texts.FACES[fight["kind"]][way], f"face:{fight['id']}:{way}"),) for way in ("stand", "run"))

    # ---- the answer

    async def _on_face(self, tap, fight_id, way):
        fights.answer(self.store, fight_id, tap.player["id"], way, self.clock())
        return Popup(after=self._faced(tap.chat_id, tap.message_id, fight_id))

    async def _faced(self, tg_id, message_id, fight_id):
        await self._finish(tg_id, message_id, texts.FACED)
        await self._settle_fight(fight_id)

    async def _answer_text(self, tg_id, player, fight, text):
        """What the player does against an attack, in own words."""
        judged = await self._judged(tg_id, player, clean_text(text), self._nick(fight["attacker_id"]))
        if not judged:
            return
        message_id, verdict = judged
        if not verdict.allowed:
            await self._finish(tg_id, message_id, texts.ANSWER_REJECTED, self._face_rows(fight))
            return
        # without the referee the words still count, but the ready stories tell it
        endings = (verdict.success_text, verdict.fail_text) if verdict.layer != 3 else None
        try:
            fights.answer(self.store, fight["id"], player["id"], "stand", self.clock(), endings, written=True)
        except Refused as refused:
            await self._finish(tg_id, message_id, texts.REFUSED[refused.code])
            return
        await self._faced(tg_id, message_id, fight["id"])

    async def _end_fights(self, now):
        await asyncio.gather(*(self._settle_fight(fight_id) for fight_id in fights.due(self.store, now)))

    # ---- the dice

    async def _settle_fight(self, fight_id):
        """The dice of an attack, for the attacker, and then the news for both."""
        fight = fights.claim(self.store, fight_id, self.clock())
        if not fight:
            return  # another tick, or the answer, was first
        attacker = self.store.player(fight["attacker_id"])
        with self.at(attacker["tg_id"]):
            result = await self._roll_fight(attacker, fight)
            if not result:
                return
            rows = (*self._escape_rows(attacker["id"]), *self._story_buttons(attacker["id"], result.action_id))
            await self._send(attacker["tg_id"], texts.fight_result(result), rows)
        self._daily_progress(attacker["id"], "play")
        await self._tell_attacked(attacker, result)
        await self._tell_city(attacker["id"], result)

    async def _roll_fight(self, attacker, fight):
        try:
            fights.check_on(self.store, fight, self.clock())
            weighed = fights.weigh(self.store, fight)
            words = texts.fight_rolling(self._nick(fight["target_id"]), fight["kind"], fight["way"], weighed)
            dice = await freetext.throw_dice(self.store, attacker["id"],
                                             self._thrower(attacker["tg_id"], None, lambda odds: words), weighed.odds)
            return fights.finish(self.store, fight, weighed, self.clock(), self.rng, dice)
        except Refused as refused:
            if refused.code == "busy":
                fights.later(self.store, fight["id"])
                return None
            text = texts.REFUSED[refused.code]
        except Exception:
            log.exception("attack %s failed", fight["id"])
            text = f"{texts.WEB_BROKE}\n{texts.ENERGY_BACK}"
        fights.release(self.store, fight["id"])
        await self._send(attacker["tg_id"], text)
        return None

    async def _tell_attacked(self, attacker, result):
        target = self.store.player(result.target_id)
        if not target["dm"]:
            return
        odds = None
        try:
            odds = fights.race(self.store, result.fight_id, target["id"], self.clock())
        except Refused:
            pass  # nothing was taken, or this player cannot run now
        weak = body.weakness(self.store, target["id"]) if result.weak else None
        rows = [(Button(texts.BUTTON_PURSUE, f"pursue:{result.fight_id}"),)] if odds else []
        with self.at(target["tg_id"]):
            await self._send(target["tg_id"], texts.attacked(attacker["nickname"], result, weak, odds),
                             (*rows, self._victim_row(target, result)))

    # ---- the pursuit

    async def _on_pursue(self, tap, fight_id):
        player_id = tap.player["id"]
        if player_id in self.store.busy:
            raise Refused("busy")
        fights.race(self.store, fight_id, player_id, self.clock())
        return Popup(after=self._pursue(tap.chat_id, tap.player, fight_id))

    async def _pursue(self, tg_id, player, fight_id):
        attacker = self.store.player(fights.get(self.store, fight_id)["attacker_id"])
        words = lambda odds: texts.pursuit_rolling(attacker["nickname"], odds)
        try:
            odds = fights.race(self.store, fight_id, player["id"], self.clock())
            dice = await freetext.throw_dice(self.store, player["id"], self._thrower(tg_id, None, words), odds)
            result = fights.catch(self.store, fight_id, player["id"], self.clock(), self.rng, dice)
        except Refused as refused:
            await self._send(tg_id, texts.REFUSED[refused.code])
            return
        await self._send(tg_id, texts.pursued(attacker["nickname"], result), ((Button(texts.BUTTON_AGAIN, "jobs"),),))
        await self._tell(attacker, texts.hunted(player["nickname"], result))

    # ---- the standing guard

    def _watch(self, player_id):
        tools, picked = body.tools(self.store, player_id), watch.tools(self.store, player_id)
        quiet = watch.quiet(self.store, player_id)
        rows = [(Button(texts.post_button(tool["name"], tool["id"] in picked), f"post:{tool['id']}"),) for tool in tools]
        names = [tool["name"] for tool in tools if tool["id"] in picked]
        return texts.watch(names, bool(tools), quiet), (*rows, (Button(texts.BUTTON_QUIET[quiet], "quiet"),))

    async def _on_watch(self, tap):
        return Popup(after=self._reply(tap.chat_id, *self._watch(tap.player["id"])))

    async def _on_post(self, tap, thing_id):
        watch.toggle(self.store, tap.player["id"], thing_id)
        return Popup(after=self._finish(tap.chat_id, tap.message_id, *self._watch(tap.player["id"])))

    async def _on_quiet(self, tap):
        watch.toggle_quiet(self.store, tap.player["id"])
        return Popup(after=self._finish(tap.chat_id, tap.message_id, *self._watch(tap.player["id"])))

    # ---- a friend in jail

    async def _on_free(self, tap, friend_id):
        self._person(friend_id)
        scene = self.store.one("SELECT id FROM scenes WHERE player_id IS NULL AND key=?", world.key(seeds.JAILBREAK))
        operations.start(self.store, tap.player["id"], scene["id"], self.clock(), friend=friend_id)
        return self._card_after(tap, texts.FREE_CARD)

    async def _tell_freed(self, player_id, friend):
        if friend["free"]:
            await self._tell(self.store.player(friend["id"]), texts.you_are_free(self._nick(player_id)))
