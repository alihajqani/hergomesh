"""Turns what players do in Telegram into game calls and messages.

This module knows nothing about a Telegram library: it sends `Send` and `Edit` objects
through the `out` function and answers a button tap with a `Popup`.
"""

import asyncio
import logging
import random
import time
from collections import deque
from contextlib import nullcontext

from hergomesh import digest, news, stats
from hergomesh.bot import arrival, crew, detective, duty, fight, goodbye, screens, square, texts, today
from hergomesh.bot.arrival import Arrival
from hergomesh.bot.behavior import Behavior
from hergomesh.bot.crew import Crew
from hergomesh.bot.dare import Dares
from hergomesh.bot.detective import Detective
from hergomesh.bot.duty import Duty
from hergomesh.bot.fight import Fights
from hergomesh.bot.goodbye import Goodbye
from hergomesh.bot.messages import REFUSED, Button, Card, Doors, Edit, Popup, Post, Roll, Send, Tap
from hergomesh.bot.screens import Screens
from hergomesh.bot.square import Square
from hergomesh.bot.today import Today
from hergomesh.game import body, city, court, dares, fights, freetext, heist, leave, missions, officer, offices, opening, operations, plans, whodunit, world
from hergomesh.game import crew as crew_rules
from hergomesh.game.errors import Refused, check_free
from hergomesh.journal import ACTOR, known_as
from hergomesh.game.rules import (BAIL_COST, ESCAPE_NEED, ROB_DIFFICULTY, ROLES, SIDES, Odds, chain_bonus, fa,
                                  nickname_ok, normalize, random_nickname)
from hergomesh.referee import HEIST_TASK
from hergomesh.store import CENTER_ID

log = logging.getLogger(__name__)

DAY = 86400
EDIT_EVERY = 10
COOL_DOWN = 30  # seconds before a group command is answered again
DICE_SECONDS = 4  # a Telegram die rolls for about this long
FACES = range(1, SIDES + 1)
BIG_STORY = 500
# Button data: the name of the action and the types of its values.
BUTTONS = {"join": (int, str), "choice": (int, str), "vote": (int, int), "city": (int,),
           "share": (int,), "report": (int,), "sue": (int,),
           "heist": (), "top": (), "here": (), "escape": (),
           "jobs": (), "job": (int, int), "write": (str,), "who": (int,), "rob": (int,),
           "bounty": (int, int), "bail": (int,), "missions": (), "claim": (str,),
           "help": (str,), **screens.BUTTONS, **arrival.BUTTONS, **duty.BUTTONS, **fight.BUTTONS,
           **today.BUTTONS, **detective.BUTTONS, **square.BUTTONS, **crew.BUTTONS, **goodbye.BUTTONS}
GROUP_ONLY = {"heist", "top", "here"}
PRIVATE_ONLY = {"jobs", "job", "write", "who", "rob", "bounty", "bail", "missions", "claim", "help",
               *screens.BUTTONS, *arrival.BUTTONS, *duty.BUTTONS, *fight.BUTTONS, *today.BUTTONS,
               *detective.PRIVATE, *square.BUTTONS, *crew.BUTTONS, *goodbye.BUTTONS}
PEOPLE = 8  # how many players the list shows
BOUNTIES = (100, 300)
GROUP_COMMANDS = ("/start", "/plan", "/heist", "/top", "/here", "/settings")
OWNER_COMMANDS = ("/ban", "/hide", "/scenes", "/drop", "/stats", "/report", "/behavior")  # not in the journal
ALARM_GAP = 600  # seconds between two alarms to the owner
LABELS_KEPT = 2000  # buttons whose words the journal remembers


class App(Screens, Arrival, Duty, Fights, Today, Detective, Dares, Square, Crew, Goodbye, Behavior):
    BIG_STORY = BIG_STORY

    def __init__(self, store, referee, out, bot_username, owner_id=None, news_channel_id=None,
                 rng=None, clock=time.time, pause=asyncio.sleep, journal=None,
                 link=None, backup=None, square_id=None, square_link="", pictures=None):
        self.store = store
        self.referee = referee
        self.journal = journal  # None: nothing is recorded or reported
        self._direct = out  # for the owner's reports, which the journal must not hold
        self.out = self._journaled(out) if journal else out
        self._labels = {}  # (chat, message) -> {button data: its words}
        self.at = lambda tg_id: nullcontext()  # the web app puts what a player sees on their open page
        self.link = link  # None: nobody watches the connection
        self.backup = backup  # makes the copy of the day when it is not there; None: no copies
        self._backup_at = float("-inf")  # when to look at the copies again
        self.inline = False  # the owner turned inline mode on, so there are dares
        self._showing = set()  # dares whose card is being edited
        self.square_id = square_id  # the group for the whole city; None: there is none
        self.square_link = square_link  # the way in, for people in other chats
        self.pictures = pictures or {}  # of the cards in the square: "seat", "passed" and "caught"
        self._door_moving = False
        self._door_at, self._door_tries = float("-inf"), 0  # when to try it again, and how often it did not move
        self._refused = set()  # pictures that Telegram did not take
        self._square_sent = deque()  # when the last requests went to the square
        self._saying = {}  # messages of the evening that are on their way -> (tries, when to try again)
        self._forgot_at = float("-inf")  # when old names were last deleted
        self._erasing = set()  # players who left and whose old messages are being removed
        self._erase_at = float("-inf")  # when to try that again after a failure
        self._alarmed_at = self._told_at = float("-inf")
        self._behavior_at, self._behavior_failed = float("-inf"), None
        self.share = None  # the web app serves a file and gives its address; None: the bot uploads
        self.web_url = ""  # the address of the web app, once it is open
        self.bot_username = bot_username
        self.owner_id = owner_id
        self.news_channel_id = news_channel_id
        self.rng = rng or random.Random()  # the game's dice
        self.names = random.Random()  # for nicknames
        self.clock = clock
        self.pause = pause
        self._asked = {}  # Telegram id -> what the next message of this player answers
        self._edited_at = {}
        self._dirty = set()  # events whose message is waiting for an edit
        self._rolling = set()  # heists whose dice are rolling in the group
        self._printing = False  # the newspaper is on its way
        self._told_cases = {}  # case -> when it was last sent to its group
        self._answered = {}  # group commands and when they were last answered
        world.seed(store)

    # ---- small helpers

    async def _send(self, chat_id, text, buttons=()):
        return await self.out(Send(chat_id, text, tuple(buttons)))

    async def _reply(self, tg_id, text, buttons=()):
        """A private message. Without buttons of its own it brings the menu keys."""
        return await self.out(Send(tg_id, text, tuple(buttons), () if buttons else self._keys()))

    async def _finish(self, chat_id, message_id, text, buttons=(), note=None):
        """Replace a waiting message, or send a new one if it never arrived."""
        if message_id is None:
            await self.out(Send(chat_id, text, tuple(buttons), note=note))
        else:
            await self.out(Edit(chat_id, message_id, text, tuple(buttons), note))

    async def _dice(self, chat_id):
        """Two animated Telegram dice. Telegram decides their numbers, so nobody can say the bot
        cheated. A die that does not arrive is rolled here; the result shows its number anyway."""
        shown = [await self.out(Roll(chat_id)) for _ in range(2)]
        if any(value in FACES for value in shown):
            await self.pause(DICE_SECONDS)
        return tuple(value if value in FACES else 1 + self.rng.randrange(SIDES) for value in shown)

    def _thrower(self, chat_id, message_id, words, thrown=None):
        """What the game calls to roll: it puts the odds in the waiting message, then the dice
        fall under it. `thrown` learns that the waiting message is used up."""
        async def throw(odds):
            if thrown is not None:
                thrown.append(odds)
            await self._finish(chat_id, message_id, words(odds))
            return await self._dice(chat_id)
        return throw

    def _nick(self, player_id):
        return self.store.player(player_id)["nickname"]

    # ---- the journal

    def page_seen(self, tg_id, what):
        """The page says what it showed."""
        self._note_person("page", what, tg_id)

    def bot_blocked(self, tg_id, blocked):
        """A player blocked the bot in private, or let it write again."""
        self._note_person("block" if blocked else "unblock", "", tg_id)

    def _note_person(self, kind, text, tg_id):
        player = self.store.player_by_tg(tg_id)
        if player and leave.until(self.store, player["id"]) is None:  # nothing is kept about who left
            self._record(kind, text, tg_id)

    def _who(self, chat_id):
        """A name for the journal; never a Telegram id."""
        if chat_id == self.news_channel_id:
            return "کانال خبر"
        if chat_id == self.square_id:
            return "میدون"
        if chat_id > 0:
            player = self.store.player_by_tg(chat_id)
            return f"{known_as(player['id'])}{player['nickname']}»" if player else "یه تازه‌وارد"
        row = self.store.one("SELECT name FROM neighborhoods WHERE chat_id=?", chat_id)
        return f"گروه محله‌ی {row['name']}" if row else "یه گروه"

    def _record(self, kind, text, chat_id, **fields):
        """Note what came in; from now on, the model requests it causes are this chat's."""
        if self.journal:
            actor = self._who(chat_id)
            ACTOR.set(actor)
            self.journal.write(kind, text, actor=actor, **fields)

    def _journaled(self, out):
        async def send(message):
            result = await out(message)
            try:
                self._note(message, result)
            except Exception as error:  # the record must never cost a player a message
                log.warning("the journal missed a message: %s", type(error).__name__)
            return result
        return send

    def _note(self, message, result):
        if isinstance(message, (Card, Post, Doors)):  # the text of a card has Telegram names
            note = texts.DOORS[message.open] if isinstance(message, Doors) else message.note
            new = isinstance(message, Post) and message.message_id is None
            self.journal.write("bot" if new else "edit", note, actor=texts.KEY_DARE,
                               **({"failed": True} if result in (None, REFUSED) else {}))
            return
        actor = self._who(message.chat_id)
        if isinstance(message, Roll):
            self.journal.write("dice", fa(result) if result else "نرسید", actor=actor)
            return
        buttons = [button for row in message.buttons for button in row]
        fields = {"buttons": [button.text for button in buttons]} if buttons else {}
        if result is None:
            fields["failed"] = True
        self.journal.write("bot" if isinstance(message, Send) else "edit", message.text,
                           actor=actor, **fields)
        message_id = result if isinstance(message, Send) else message.message_id
        if result is not None and buttons:
            self._labels[message.chat_id, message_id] = {b.data: b.text for b in buttons if b.data}
            while len(self._labels) > LABELS_KEPT:
                del self._labels[next(iter(self._labels))]

    async def _alarm(self, now):
        """Errors reach the owner at once, but not more often than every few minutes.
        They stay in the list until they are delivered."""
        if not (self.journal and self.owner_id and self.journal.alarms):
            return
        if now - self._alarmed_at < ALARM_GAP or self._offline():
            return
        alarms = list(self.journal.alarms)
        self._alarmed_at = now  # before the message, so the next tick does not repeat it
        if await self._direct(Send(self.owner_id, texts.alarm(alarms[0], len(alarms) - 1))) is not None:
            del self.journal.alarms[:len(alarms)]  # new ones may have come in the meantime

    def _offline(self):
        return self.link is not None and self.link.down

    async def _tell_outages(self, now):
        """After an outage the owner hears how long it was."""
        if not (self.link and self.owner_id) or self._offline() or now - self._told_at < ALARM_GAP:
            return
        outages = self.link.outages()
        if not outages:
            return
        self._told_at = now  # before the message, so the next tick does not repeat it
        spans = [(digest.clock(start, dates=True), digest.clock(end, dates=True), round((end - start) / 60))
                 for start, end in outages]
        if await self._direct(Send(self.owner_id, texts.outages(spans))) is not None:
            self.link.told(outages)

    async def _back_up(self, now):
        """The copy of the database, in a thread, because a big one takes a while. After a failure the
        next try is an hour later."""
        if self.backup is None or now < self._backup_at:
            return
        self._backup_at = now + digest.HOUR  # before the thread, so the next tick does not repeat it
        try:
            await asyncio.to_thread(self.backup, now)
        except Exception:
            log.exception("the daily copy of the database failed")

    async def _hourly(self, now):
        if not (self.journal and self.owner_id):
            return
        last = self.store.meta_get("report_at")
        if last is not None and now - float(last) < digest.HOUR:
            return
        self.store.meta_set("report_at", now)  # before the model, so the next tick does not repeat it
        if last is not None:
            await self._report(float(last), now)

    async def _report(self, since, until, asked=False):
        """The model tells the owner what happened. An hour without players is not reported,
        unless the owner asked."""
        entries = await asyncio.to_thread(self.journal.read, since, until + 1 if asked else until)
        if digest.has_play(entries):
            text = await digest.report(self.referee, entries, since, until)
        elif asked:
            text = texts.REPORT_EMPTY
        else:
            return
        await self._direct(Send(self.owner_id, text, (), self._keys() if asked else ()))

    def _player(self, tg_id, neighborhood_id=CENTER_ID):
        """The player for this Telegram account, made on first contact."""
        player = self.store.player_by_tg(tg_id)
        if player and player["banned"]:  # perhaps the empty row of somebody who left
            return player, False
        if player:
            body.ensure(self.store, player["id"], self.names)  # for players from before bodies
            if player["neighborhood_id"] == CENTER_ID and neighborhood_id != CENTER_ID:
                # A player belongs to the first neighborhood they play in.
                self.store.run("UPDATE players SET neighborhood_id=? WHERE id=?",
                               neighborhood_id, player["id"])
                player = self.store.player(player["id"])
            return player, False
        for _ in range(50):
            nickname = random_nickname(self.names)
            if not self.store.player_by_nick(nickname):
                break
        else:  # the random names are running out: number the player
            number = self.store.one("SELECT COALESCE(MAX(id), 0) FROM players")[0]
            nickname = None
            while not nickname or self.store.player_by_nick(nickname):
                number += 1
                nickname = texts.NUMBERED_NICKNAME.format(fa(number))
        player = self.store.create_player(tg_id, nickname, self.clock(), neighborhood_id)
        body.ensure(self.store, player["id"], self.names)
        return player, True

    def _named(self, player):
        """The nickname, with the title the player has earned."""
        title = texts.TITLES.get(news.title(player))
        return f"{player['nickname']} ({title})" if title else player["nickname"]

    def _touch(self, neighborhood_id):
        self.store.run("UPDATE neighborhoods SET active_at=? WHERE id=?",
                       self.clock(), neighborhood_id)

    def _plan_button(self):
        return (Button(texts.BUTTON_PLAN, url=f"https://t.me/{self.bot_username}?start=plan"),)

    def _again_row(self):
        """What to do next in a group, under the end of an event."""
        return (Button(texts.BUTTON_HEIST, "heist"), *self._plan_button())

    def _escape_rows(self, player_id):
        """What is left to do in jail: the ways out, a try with the dice or one of the crew, and the cell."""
        if self.store.player(player_id)["jail_until"] <= self.clock():
            return ()
        out = ((Button(texts.BUTTON_ESCAPE, "escape"),),)
        return (*(out if plans.may_escape(self.store, player_id, self.clock()) else ()),
                *self._crew_free_rows(player_id), *self._cell_rows(player_id), *self._plan_rows(player_id))

    def _group_menu(self):
        return (self._again_row(),
                (Button(texts.BUTTON_TOP, "top"), Button(texts.BUTTON_HERE, "here")))

    def _report_button(self, action_id):
        return Button(texts.BUTTON_REPORT, f"report:{action_id}")

    def _story_buttons(self, player_id, action_id):
        """Under a player's own story: the next job, and sharing for who has a group to share in."""
        hood = self.store.neighborhood(self.store.player(player_id)["neighborhood_id"])
        if whodunit.of_action(self.store, action_id):  # not before the neighborhood has guessed
            share = (Button(texts.BUTTON_CASES, "case"),)
        else:
            share = (Button(texts.BUTTON_SHARE, f"share:{action_id}"),) if hood["chat_id"] is not None else ()
        return ((Button(texts.BUTTON_AGAIN, "jobs"), *share),)

    async def _publish(self, chat_id, action_id, text, *rows):
        """Show a story where others read it, and remember the place in case it is hidden."""
        message_id = await self._send(chat_id, text, ((self._report_button(action_id),), *rows))
        if message_id is not None:
            news.posted(self.store, action_id, chat_id, message_id)
            if news.is_hidden(self.store, action_id):  # hidden while it was on its way
                await self._take_down(action_id)
        return message_id

    async def _take_down(self, action_id):
        """Remove a hidden story from every message that shows it. An open trial goes on."""
        trials = self.store.all("SELECT id FROM events WHERE kind='trial' AND state!='done'"
                                " AND json_extract(data, '$.action')=?", action_id)
        await asyncio.gather(
            *(self.out(Edit(post["chat_id"], post["message_id"], texts.STORY_HIDDEN))
              for post in news.posts(self.store, action_id)),
            *(self._edit_event(trial["id"], *self._view(trial["id"])) for trial in trials))

    def _top(self):
        players = [{"nickname": self._named(p), "coins": p["coins"]} for p in self.store.all(
            "SELECT * FROM players WHERE banned=0 ORDER BY coins DESC, id LIMIT 10")]
        hoods = self.store.all(
            "SELECT n.name, SUM(p.coins) AS coins FROM neighborhoods n"
            " JOIN players p ON p.neighborhood_id=n.id WHERE n.chat_id IS NOT NULL AND p.banned=0"
            " GROUP BY n.id ORDER BY coins DESC LIMIT 5")
        return texts.top(players, hoods)

    # ---- private chat

    async def recover(self):
        """Call once at the start: explain the plans that the last stop cut off."""
        offices.recover(self.store)
        fights.recover(self.store)
        dares.wait_for_taps(self.store, self.clock())
        for tg_id, message_id in plans.refund_open(self.store):
            await self._finish(tg_id, message_id, texts.RESTARTED)
        for row in self.store.all("SELECT tg_id, message_id FROM waiting"
                                  " JOIN players ON players.id=player_id"):
            await self._finish(row["tg_id"], row["message_id"], texts.RESTARTED)
        self.store.run("DELETE FROM waiting")

    async def private_message(self, tg_id, text):
        written = text
        player, is_new = self._player(tg_id)
        if leave.until(self.store, player["id"]) is not None:
            await self._send(tg_id, self._shut(player))  # and nothing about this person is kept again
            return
        if not player["dm"]:
            self.store.run("UPDATE players SET dm=1 WHERE id=?", player["id"])
        text = texts.COMMAND_OF.get(text.strip(), text)
        asked = self._asked.pop(tg_id, None)
        if asked == "daily" and not self._daily_waits(player["id"]):
            asked = None
        if asked and not text.lstrip().startswith("/"):
            text = f"/{asked} {text}"
        parts = text.split(maxsplit=1)
        command = parts[0].partition("@")[0].lower() if parts else ""
        arg = parts[1].strip() if len(parts) > 1 else ""
        if not (tg_id == self.owner_id and command in OWNER_COMMANDS):
            self._record("player", written, tg_id)

        if player["banned"] and command not in goodbye.COMMANDS:
            await self._send(tg_id, texts.REFUSED["banned"])
            return
        if not text.lstrip().startswith("/"):
            command, arg = "/plan", text.strip()
            attack = fights.alarm(self.store, player["id"], self.clock())
            if attack and not texts.is_lost(arg):
                await self._answer_text(tg_id, player, attack, arg)
                return
            if (opening.pending(self.store, player["id"]) and "#" not in arg
                    and not operations.current(self.store, player["id"], self.clock())):
                if texts.is_lost(arg):
                    await self._show_opening(tg_id, player, greet=False)
                else:
                    await self._opening_text(tg_id, player, arg)
                return
        if command in ("/plan", "/go"):
            if not arg:
                await self._offer_jobs(tg_id, player)
            elif texts.is_lost(arg) and not operations.current(self.store, player["id"], self.clock()):
                if is_new and await self._show_opening(tg_id, player):
                    return
                await self._reply(tg_id, texts.HELP)
                await self._offer_jobs(tg_id, player)
            elif "#" in arg and command == "/plan" and not self._in_chase(player["id"]):
                # something against another player
                await self._attack_text(tg_id, player, arg)
            else:
                await self._free_text(tg_id, player, arg, final=command == "/go")
            return
        if command == "/daily":
            await (self._daily_text(tg_id, player, arg) if arg and not texts.is_lost(arg)
                   else self._show_daily(tg_id, player["id"]))
            return
        if command == "/case":
            await self._show_cases(tg_id, player)
            return
        if command == "/privacy":
            await self._show_privacy(tg_id)
            return
        if command == "/forget":
            await self._ask_leave(tg_id, player)
            return
        if command == "/paper":
            await self._show_paper(tg_id, player["id"])
            return
        if command == "/dare" or (command == "/start" and arg == "dare"):
            await self._show_dare_help(tg_id)
            return
        if command == "/start" and arg == "square" and self.square_id is not None:
            await self._start_calls(tg_id, player)
            return
        if command == "/start" and arg == "crew":
            await self._start_crew(tg_id, player, is_new)
            return
        if command == "/start" and arg == "daily":  # from the card of a friend
            if opening.fresh(self.store, player["id"]):
                await self._reply(tg_id, texts.arrival(player["nickname"]))
            if is_new:
                stats.invited(self.store)
            await self._show_daily(tg_id, player["id"])
            return
        if command == "/start":
            if await self._show_opening(tg_id, player):
                return
            scene_id = opening.next_scene(self.store, player["id"])
            if scene_id:  # the way to the first operation may have been lost
                await self._reply(tg_id, texts.WEDDING, ((Button(texts.BUTTON_WEDDING, f"scene:{scene_id}"),),))
                return
            if arg != "plan" or not player["dm"]:  # the rules come first, once
                await self._reply(tg_id, texts.welcome(player["nickname"]))
            if arg == "plan":  # from the button in a group
                await self._offer_jobs(tg_id, player)
            return
        elif command == "/me":
            await self._reply(tg_id, self._me(player),
                              (*self._escape_rows(player["id"]),
                               (Button(texts.BUTTON_GYM, "gym"), Button(texts.BUTTON_OFFICES, "offices")),
                               (Button(texts.BUTTON_WATCH, "watch"), Button(texts.BUTTON_NICK, "write:nick")),
                               (Button(texts.BUTTON_CREW, "crew"),)))
            return
        elif command == "/people":
            await self._people(tg_id, player)
            return
        elif command == "/top":
            reply = self._top()
        elif command == "/missions":
            await self._show_missions(tg_id, player["id"])
            return
        elif command == "/help":
            section = arg.lower()
            if section in texts.HELP_SECTIONS:
                await self._reply(tg_id, texts.HELP_SECTIONS[section])
            else:
                await self._reply(tg_id, texts.HELP, self._help_buttons())
            return
        elif command == "/nick":
            reply = self._rename(player, arg) if arg else texts.ASK["nick"]
            if reply in (texts.ASK["nick"], texts.NICK_BAD, texts.NICK_TAKEN):
                self._asked[tg_id] = "nick"
        elif command in ("/bounty", "/bail"):
            reply = self._coins_command(player, command, arg)
        elif command in ("/ban", "/hide") and tg_id == self.owner_id:
            reply = await self._owner(command, arg)
        elif command == "/scenes" and tg_id == self.owner_id:
            reply = texts.owner_scenes(self.store.all(
                "SELECT scenes.id, title, tier, hidden, nickname FROM scenes"
                " JOIN players ON players.id=player_id ORDER BY scenes.id DESC LIMIT 15"))
        elif command == "/drop" and tg_id == self.owner_id:
            number = arg.removeprefix("#")
            dropped = number.isdecimal() and len(number) <= 12 and world.hide_scene(self.store, int(number))
            reply = texts.OWNER_DONE if dropped else texts.OWNER_UNKNOWN
        elif command == "/stats" and tg_id == self.owner_id:
            reply = texts.stats(stats.report(self.store, self.clock(), with_square=self.square_id is not None))
        elif command == "/report" and tg_id == self.owner_id and self.journal:
            now = self.clock()
            await self._report(now - digest.HOUR, now, asked=True)
            return
        elif command == "/behavior" and tg_id == self.owner_id and self.journal:
            await self._ask_behavior(tg_id, arg)
            return
        else:
            reply = texts.HELP
        await self._reply(tg_id, reply)

    def _in_chase(self, player_id):
        job = operations.current(self.store, player_id, self.clock())
        return job is not None and job.state == "chase"

    def _me(self, player):
        energy = self.store.energy(player["id"], self.clock())
        title = texts.TITLES.get(news.title(player))
        hood = self.store.neighborhood(player["neighborhood_id"])["name"]
        met = officer.about(self.store, player["id"], self.clock())
        return "\n".join((texts.profile(player, hood, title, energy, self.clock()),
                          texts.crew_line(crew_rules.count(self.store, player["id"], self.clock())),
                          *((texts.officer_about(met),) if met["met"] else ()),
                          texts.belongings(body.skills(self.store, player["id"]),
                                           body.tools(self.store, player["id"])),
                          texts.weakness(body.weakness(self.store, player["id"]))))

    def _rename(self, player, nickname):
        nickname = normalize(nickname)
        if not nickname_ok(nickname):
            return texts.NICK_BAD
        holder = self.store.player_by_nick(nickname)
        if holder and holder["id"] != player["id"]:
            return texts.NICK_TAKEN
        self.store.run("UPDATE players SET nickname=? WHERE id=?", nickname, player["id"])
        return texts.NICK_SET.format(nickname)

    def _coins_command(self, player, command, arg):
        try:
            if command == "/bail":
                nickname = arg.lstrip("#")
                plans.bail(self.store, player["id"], nickname, self.clock())
                return texts.bailed(normalize(nickname))
            nickname, amount = arg.lstrip("#").rsplit(maxsplit=1)
            amount = int(amount)
            if abs(amount) > 10**9:
                raise ValueError
            value = plans.place_bounty(self.store, player["id"], nickname, amount, self.clock())
            return texts.bounty_placed(normalize(nickname), value)
        except ValueError:
            return texts.BOUNTY_HELP
        except Refused as refused:
            return texts.REFUSED[refused.code]

    async def _owner(self, command, arg):
        number = arg.removeprefix("#")
        story = int(number) if number.isdecimal() and len(number) <= 12 else None
        if command == "/hide":
            if story is None:
                return texts.OWNER_UNKNOWN
            news.hide(self.store, story)
            hidden = [story]
        else:
            # "#12" is the author of story 12: a nickname may have moved to someone else.
            if arg.startswith("#"):
                player_id = news.author(self.store, story)
            else:
                player = self.store.player_by_nick(arg)
                player_id = player["id"] if player else None
            if player_id is None:
                return texts.OWNER_UNKNOWN
            hidden = news.ban(self.store, player_id)
        for action_id in hidden:
            await self._take_down(action_id)
        return texts.OWNER_DONE

    async def _offer_jobs(self, tg_id, player):
        """The open job, or else ready jobs, scenes of the city and the way to write a plan."""
        try:
            check_free(self.store.player(player["id"]), self.clock())
        except Refused as refused:
            await self._reply(tg_id, texts.REFUSED[refused.code], self._escape_rows(player["id"]))
            return
        job = operations.current(self.store, player["id"], self.clock())
        if job:
            await self._show_card(tg_id, None, job)
            return
        offers = [(level, self.names.randrange(len(jobs))) for level, jobs in texts.JOBS.items()]
        scenes = self._offered_scenes(player["id"])
        text = texts.jobs([(level, texts.JOBS[level][place]) for level, place in offers],
                          self.store.energy(player["id"], self.clock()))
        await self._reply(tg_id, f"{text}\n\n{texts.scenes(scenes)}", (
            tuple(Button(texts.LEVELS[level], f"job:{level}:{place}") for level, place in offers),
            *self._scene_rows(scenes),
            (Button(texts.BUTTON_OWN_PLAN, "write:plan"),)))

    def _help_buttons(self):
        return tuple(tuple(Button(label, data) for label, data in row) for row in texts.HELP_BUTTONS)

    async def _show_missions(self, tg_id, player_id, note=""):
        rows = missions.status(self.store, player_id, self.clock())
        buttons = [(Button(f"🎁 گرفتن {fa(row['reward'])} سکه", f"claim:{row['key']}"),)
                   for row in rows if row["progress"] and not row["claimed"]]
        buttons.append((Button(texts.KEY_DAILY, "daily"), Button(texts.BUTTON_PAPER, "paper")))
        buttons.append((Button(texts.BUTTON_CASES, "case"), Button("🔄 تازه‌سازی", "missions")))
        text = texts.missions_board(rows)
        await self._reply(tg_id, f"{note}\n\n{text}" if note else text, buttons)

    def _daily_progress(self, player_id, key):
        """Record a completed goal without adding another message to the game flow."""
        return missions.progress(self.store, player_id, key, self.clock())

    async def _on_missions(self, tap):
        return Popup(after=self._show_missions(tap.chat_id, tap.player["id"]))

    async def _on_claim(self, tap, key):
        reward = missions.claim(self.store, tap.player["id"], key, self.clock())
        note = (f"🎉 {fa(reward)} سکه گرفتی!" if reward is not None else
                "این جایزه هنوز آماده نیست یا قبلاً گرفتی‌ش.")
        return Popup(after=self._show_missions(tap.chat_id, tap.player["id"], note))

    async def _on_help(self, tap, section):
        if section not in texts.HELP_SECTIONS:
            return texts.BAD_BUTTON
        return Popup(after=self._reply(tap.chat_id, texts.HELP_SECTIONS[section]))

    async def _people(self, tg_id, player):
        """Other players: the own neighborhood first, then the richest."""
        others = self.store.all(
            "SELECT * FROM players WHERE banned=0 AND id!=?"
            " ORDER BY neighborhood_id=? DESC, coins DESC, id LIMIT ?",
            player["id"], player["neighborhood_id"], PEOPLE)
        if not others:
            await self._reply(tg_id, texts.NO_PEOPLE)
            return
        await self._reply(tg_id, texts.PEOPLE, [
            (Button(texts.person_button(other, self.clock()), f"who:{other['id']}"),)
            for other in others])

    async def _plan(self, tg_id, player, text, **ready):
        """Play a plan that is decided by one roll: a ready job, or picking a pocket.
        `ready` holds the difficulty and the target of one the game wrote."""
        message_id = await self._send(tg_id, texts.WAITING)
        thrown = []
        try:
            outcome = await self._wait_with_progress(
                tg_id, message_id,
                plans.submit_plan(self.store, self.referee, player["id"], text,
                                  self.clock, self.rng, message_id, **ready,
                                  throw=self._thrower(tg_id, message_id, texts.rolling, thrown)),
                thrown=thrown)
        except Refused as refused:
            await self._finish(tg_id, message_id, texts.REFUSED[refused.code],
                               self._escape_rows(player["id"]))
            return
        stats.seen(self.store, player["id"], self.clock())
        if outcome.status != "done":
            reply = texts.REJECTED if outcome.status == "rejected" else texts.INTERRUPTED
            await self._finish(tg_id, message_id, reply)
            return
        if thrown:
            message_id = None  # the result comes under the dice
        lines = [texts.dice_line(outcome), "",
                 ("✅ " if outcome.success else "❌ ") + outcome.story, ""]
        if outcome.success:
            lines.append(texts.coins_line(outcome.delta, outcome.bounty, outcome.links,
                                          chain_bonus(outcome.links)))
        if outcome.penalty:
            lines.append(texts.JAILED if outcome.penalty == "jail" else texts.HOSPITAL)
        if outcome.layer == 3:
            lines.append(texts.NO_REFEREE)
        await self._finish(tg_id, message_id, self._with_officer(player["id"], "\n".join(lines).strip()),
                           (*self._escape_rows(player["id"]),
                            *self._story_buttons(player["id"], outcome.action_id)))
        await self._after_plan(player["id"], outcome)
        self._daily_progress(player["id"], "play")

    async def _after_plan(self, player_id, outcome):
        """Tell the victim, the neighborhood's chain and the news channel."""
        if outcome.target_id:
            target = self.store.player(outcome.target_id)
            if target["dm"]:
                await self._send(
                    target["tg_id"],
                    texts.victim_notice(self._nick(player_id), outcome.story, outcome.success,
                                        outcome.delta),
                    (self._victim_row(target, outcome),))
        await self._tell_city(player_id, outcome)

    def _victim_row(self, target, outcome):
        """What somebody who was attacked can do about the story."""
        report = self._report_button(outcome.action_id)
        if outcome.success and target["neighborhood_id"] != CENTER_ID:  # the court sits in a group
            return Button(texts.BUTTON_SUE, f"sue:{outcome.action_id}"), report
        return (report,)

    async def _tell_city(self, player_id, outcome):
        hood = self.store.neighborhood(self.store.player(player_id)["neighborhood_id"])
        if outcome.links in (3, 5, 10):
            await self._send(hood["chat_id"], texts.chain_announcement(outcome.links))
        if self.news_channel_id and outcome.delta >= BIG_STORY and not whodunit.of_action(self.store, outcome.action_id):
            await self._publish(self.news_channel_id, outcome.action_id, outcome.story)

    # ---- groups

    def _is_hood(self, chat_id) -> bool:
        """Groups have negative ids. The news channel and the square belong to the whole city."""
        return chat_id < 0 and chat_id not in (self.news_channel_id, self.square_id)

    def bot_removed(self, chat_id):
        if chat_id == self.square_id:
            self._warn(texts.SQUARE_LOST)
            return
        if self.store.run("UPDATE neighborhoods SET events_on=0 WHERE chat_id=?", chat_id).rowcount:
            stats.removed(self.store)

    async def chat_moved(self, old_chat_id, new_chat_id):
        """A group became a supergroup: it gets a new id and keeps its neighborhood.

        Messages in the old chat cannot be edited, so its open events are posted again.
        """
        if old_chat_id == self.square_id:
            self.square_id = new_chat_id  # until the next start, which reads .env again
            dares.moved(self.store)
            notice = texts.square_moved(new_chat_id)  # not an alarm: those hide long numbers
            if not self.owner_id or await self._direct(Send(self.owner_id, notice)) is None:
                self._warn(notice)
            return
        if not self.store.one("SELECT 1 FROM neighborhoods WHERE chat_id=?", old_chat_id):
            return
        with self.store.tx():
            self.store.run("UPDATE neighborhoods SET chat_id=NULL WHERE chat_id=?", new_chat_id)
            self.store.run("UPDATE neighborhoods SET chat_id=? WHERE chat_id=?",
                           new_chat_id, old_chat_id)
        for event in self.store.all("SELECT id FROM events WHERE state!='done' ORDER BY id"):
            messages = self.store.event_data(event["id"]).get("messages", [])
            kept = [message for message in messages if message[0] != old_chat_id]
            if len(kept) < len(messages):
                self.store.update_event_data(event["id"], messages=kept)
                await self._post_event(event["id"], new_chat_id)

    async def bot_added(self, chat_id):
        if not self._is_hood(chat_id):
            return
        hood = self.store.neighborhood_for_chat(chat_id)
        self.store.run("UPDATE neighborhoods SET events_on=1 WHERE id=?", hood["id"])
        await self._send(chat_id, texts.group_intro(hood["name"]), self._group_menu())

    def _repeated(self, *key, every=COOL_DOWN) -> bool:
        """True if this was answered a moment ago, so that nobody can make the bot flood."""
        now = self.clock()
        if now - self._answered.get(key, float("-inf")) < every:
            return True
        self._answered[key] = now
        return False

    async def group_message(self, chat_id, tg_id, text, is_admin=False):
        parts = text.split()
        if not parts:
            return
        command, _, addressed_to = parts[0].partition("@")
        command = command.lower()
        if command not in GROUP_COMMANDS:
            return
        if addressed_to and addressed_to.lower() != self.bot_username.lower():
            return
        if not self._is_hood(chat_id):
            if chat_id == self.square_id and command == "/start":
                await self._show_rules()
            return
        hood = self.store.neighborhood_for_chat(chat_id)
        self._touch(hood["id"])
        self._record("player", text, chat_id, by=self._who(tg_id))

        if command == "/heist":  # a heist limits itself; only the refusal can repeat
            problem = await self._start_heist(hood)
            if problem and not self._repeated(chat_id, command):
                await self._send(chat_id, problem)
            return
        # /here and /settings answer one person, the others answer the whole group.
        who = tg_id if command in ("/here", "/settings") else None
        if not (command == "/settings" and is_admin) and self._repeated(chat_id, command, who):
            return
        if command == "/plan":
            # Writing here would show the player's real name next to the plan.
            await self._send(chat_id, texts.PLAN_IN_PRIVATE, (self._plan_button(),))
        elif command == "/start":
            await self._send(chat_id, texts.group_intro(hood["name"]), self._group_menu())
        elif command == "/top":
            await self._send(chat_id, self._top(), (self._again_row(),))
        elif command == "/here":
            await self._send(chat_id, self._move(tg_id, hood["id"]))
        else:
            await self._send(chat_id, self._settings(hood["id"], parts[1:], is_admin))

    async def _start_heist(self, hood):
        """Open a heist for a player. Returns the reason when it cannot open now."""
        wait = heist.wait(self.store, hood["id"], self.clock(), by_hand=True)
        if wait != 0:
            return texts.heist_not_now(wait)
        event_id = heist.open_heist(self.store, hood["id"], self.clock(), by_hand=True)
        return None if await self._post_heist(hood, event_id) else texts.SEND_FAILED

    def _move(self, tg_id, neighborhood_id):
        player, _ = self._player(tg_id, neighborhood_id)
        if player["banned"]:
            return self._shut(player)
        if player["neighborhood_id"] != neighborhood_id:
            if self.clock() - player["moved_at"] < 7 * DAY:
                return texts.HERE_WAIT
            self.store.run("UPDATE players SET neighborhood_id=?, moved_at=? WHERE id=?",
                           neighborhood_id, self.clock(), player["id"])
        return texts.HERE_SET

    def _settings(self, neighborhood_id, args, is_admin):
        value = args[0].lower() if args else ""
        if is_admin and value in ("on", "off"):
            self.store.run("UPDATE neighborhoods SET events_on=? WHERE id=?",
                           value == "on", neighborhood_id)
        elif is_admin and value.isdigit() and len(value) <= 4 and 5 <= int(value) <= 1440:
            self.store.run("UPDATE neighborhoods SET event_gap=? WHERE id=?",
                           int(value) * 60, neighborhood_id)
        else:
            return texts.SETTINGS_HELP
        return texts.SETTINGS_SAVED

    # ---- buttons

    async def callback(self, chat_id, tg_id, data, message_id=None) -> Popup:
        try:
            name, *raw = data.split(":")
            types = BUTTONS[name]
            if len(raw) != len(types):
                raise ValueError
            values = [kind(value) for kind, value in zip(types, raw)]
            if any(isinstance(v, int) and abs(v) > 2**62 for v in values):
                raise ValueError
        except (KeyError, ValueError):
            return Popup(texts.BAD_BUTTON)

        if name in PRIVATE_ONLY and chat_id != tg_id:
            return Popup(texts.BAD_BUTTON)  # the answer is for this player alone
        if name in GROUP_ONLY and not self._is_hood(chat_id):
            return Popup(texts.BAD_BUTTON)

        neighborhood_id = 0
        if self._is_hood(chat_id):
            neighborhood_id = self.store.neighborhood_for_chat(chat_id)["id"]
            self._touch(neighborhood_id)
        player, is_new = self._player(tg_id, neighborhood_id or CENTER_ID)
        if leave.until(self.store, player["id"]) is not None or player["banned"] and name not in goodbye.BUTTONS:
            return Popup(self._shut(player))
        if not player["banned"]:
            stats.seen(self.store, player["id"], self.clock())
        if self._asked.get(chat_id) in ("go", "daily"):
            del self._asked[chat_id]  # any other button means: not yet
        tap = Tap(player, chat_id, message_id, neighborhood_id)
        label = self._labels.get((chat_id, message_id), {}).get(data, data)
        self._record("tap", label, chat_id, data=data,
                     **({"by": self._who(tg_id)} if chat_id != tg_id else {}))
        try:
            reply = await getattr(self, f"_on_{name}")(tap, *values)
        except Refused as refused:
            reply = texts.REFUSED[refused.code]
        popup = reply if isinstance(reply, Popup) else Popup(reply)
        if is_new:
            popup.text = f"{popup.text}\n{texts.NEW_PLAYER.format(player['nickname'])}".strip()
        popup.text = popup.text[:200]
        if self.journal:
            if popup.text:
                self.journal.write("popup", popup.text, actor=self._who(chat_id))
            if popup.after:  # it runs in another task, which must know who is acting
                popup.after = self._as(ACTOR.get(), popup.after)
        return popup

    @staticmethod
    async def _as(actor, work):
        ACTOR.set(actor)
        return await work

    async def _on_heist(self, tap):
        problem = await self._start_heist(self.store.neighborhood(tap.neighborhood_id))
        return problem or texts.HEIST_STARTED

    async def _on_top(self, tap):
        if not self._repeated(tap.chat_id, "/top"):
            await self._send(tap.chat_id, self._top(), (self._again_row(),))
        return Popup()

    async def _on_here(self, tap):
        return self._move(tap.player["tg_id"], tap.neighborhood_id)

    async def _on_escape(self, tap):
        player_id = tap.player["id"]
        if tap.chat_id != tap.player["tg_id"]:  # in a group only the popup is private, so no dice
            return texts.escaped(*plans.escape(self.store, player_id, self.clock(), self.rng))
        plans.check_escape(self.store, player_id, self.clock())
        return Popup(after=self._show_escape(tap.chat_id, player_id))

    async def _show_escape(self, tg_id, player_id):
        throw = self._thrower(tg_id, None, lambda odds: texts.escape_rolling(odds.need))
        try:
            dice = await freetext.throw_dice(self.store, player_id, throw, Odds(ESCAPE_NEED))
            rolled, need, free = plans.escape(self.store, player_id, self.clock(), self.rng, dice)
        except Refused as refused:
            await self._send(tg_id, texts.REFUSED[refused.code])
            return
        await self._send(tg_id, self._with_officer(player_id, texts.escaped(rolled, need, free)),
                         ((Button(texts.BUTTON_AGAIN, "jobs"),),) if free else self._escape_rows(player_id))

    async def _on_jobs(self, tap):
        return Popup(after=self._offer_jobs(tap.chat_id, tap.player))

    async def _on_job(self, tap, level, place):
        jobs = texts.JOBS.get(level, ())
        if not 0 <= place < len(jobs):
            return texts.BAD_BUTTON
        return Popup(after=self._plan(tap.chat_id, tap.player, jobs[place], difficulty=level))

    async def _on_write(self, tap, what):
        if what not in texts.ASK:
            return texts.BAD_BUTTON
        self._asked[tap.chat_id] = what
        return Popup(after=self._reply(tap.chat_id, texts.ASK[what]))

    def _person(self, player_id):
        person = self.store.player(player_id)
        if not person or person["banned"]:
            raise Refused("unknown_target")
        return person

    async def _on_who(self, tap, player_id):
        return Popup(after=self._reply(tap.chat_id, *self._person_card(self._person(player_id))))

    def _person_card(self, person):
        """Another player, and what can be done to them or for them."""
        player_id, now = person["id"], self.clock()
        rows = [tuple(Button(texts.BUTTON_BOUNTY.format(fa(amount)),
                             f"bounty:{player_id}:{amount}") for amount in BOUNTIES)]
        if person["protected_until"] <= now:
            rows.insert(0, (Button(texts.BUTTON_ROB, f"rob:{player_id}"), Button(texts.BUTTON_FIGHT, f"fight:{player_id}")))
        if person["jail_until"] > now:
            rows.append((Button(texts.BUTTON_BAIL.format(fa(BAIL_COST)), f"bail:{player_id}"),
                         Button(texts.BUTTON_FREE, f"free:{player_id}")))
        card = texts.person(person, texts.TITLES.get(news.title(person)), now)
        if person["protected_until"] <= now:
            card += f"\n\n{texts.rob_odds(person['coins'])}"
        return card, rows

    async def _on_rob(self, tap, player_id):
        plan = texts.ROB_PLAN.format(self._person(player_id)["nickname"])
        return Popup(after=self._plan(tap.chat_id, tap.player, plan, difficulty=ROB_DIFFICULTY,
                                      target_id=player_id))

    async def _on_bounty(self, tap, player_id, amount):
        nickname = self._person(player_id)["nickname"]
        return texts.bounty_placed(nickname, plans.place_bounty(
            self.store, tap.player["id"], nickname, amount, self.clock()))

    async def _on_bail(self, tap, player_id):
        nickname = self._person(player_id)["nickname"]
        plans.bail(self.store, tap.player["id"], nickname, self.clock())
        return texts.bailed(nickname)

    async def _on_join(self, tap, event_id, role):
        event = self.store.event(event_id)
        if not tap.neighborhood_id and event and event["neighborhood_id"] != tap.player["neighborhood_id"]:
            return texts.CLOSED  # from the page, which can ask for any number
        status = heist.join(self.store, event_id, tap.player["id"], role, self.clock())
        if status == "closed":
            return texts.CLOSED
        self._dirty.add(event_id)  # the next tick edits the message; the popup cannot wait for it
        template = texts.JOINED if status == "joined" else texts.ROLE_CHANGED
        return template.format(texts.ROLE_NAMES[role])

    async def _on_choice(self, tap, event_id, choice):
        status = heist.choose(self.store, event_id, tap.player["id"], choice, self.clock())
        if status == "ok":
            return texts.CHOICE[choice]
        return texts.NOT_MEMBER if status == "not_member" else texts.CLOSED

    async def _on_vote(self, tap, event_id, choice):
        # The page has no group around it: there a player votes in the own neighborhood.
        hood = tap.neighborhood_id or tap.player["neighborhood_id"]
        return texts.VOTE[court.vote(self.store, event_id, tap.player["id"], choice, self.clock(), hood)]

    async def _on_city(self, tap, event_id):
        status = city.join_city(self.store, event_id, tap.player["id"], self.clock())
        if status == "joined":
            self._dirty.add(event_id)
        return {"joined": texts.CITY_JOINED, "already": texts.CITY_ALREADY,
                "closed": texts.CLOSED}[status]

    async def _on_share(self, tap, action_id):
        case = whodunit.of_action(self.store, action_id)
        if case and case["state"] == "done":  # the secret of a thief who got away: this tells it
            return await self._own_up(tap.player, case["id"])
        chat_id, story = news.share_story(self.store, action_id, tap.player["id"], self.clock())
        if await self._publish(chat_id, action_id, f"📣 {story}", self._plan_button()) is None:
            news.unshare(self.store, action_id)
            return texts.SEND_FAILED
        return texts.SHARED

    async def _on_report(self, tap, action_id):
        reported = self.store.one("SELECT 1 FROM reports WHERE action_id=?", action_id)
        hidden_now = news.report(self.store, action_id, tap.player["id"])
        if not reported:
            await self._tell_owner(action_id)
        if hidden_now:
            await self._take_down(action_id)
        return texts.REPORTED

    async def _tell_owner(self, action_id):
        """The first report of a story reaches the owner, with the commands to act."""
        action = self.store.one("SELECT * FROM actions WHERE id=?", action_id)
        if not action or not self.owner_id:
            return
        author = news.author(self.store, action_id)
        await self._send(self.owner_id, texts.report_notice(
            action_id, action["story"], self._nick(author) if author else None))

    async def _on_sue(self, tap, action_id):
        event_id = court.open_lawsuit(self.store, tap.player["id"], action_id, self.clock())
        hood = self.store.neighborhood(self.store.event(event_id)["neighborhood_id"])
        if not await self._post_event(event_id, hood["chat_id"]):
            self.store.run("DELETE FROM events WHERE id=?", event_id)  # nobody saw this court
            return texts.SEND_FAILED
        return texts.SUED

    # ---- event messages

    def _view(self, event_id):
        """The text and buttons of an open event."""
        event = self.store.event(event_id)
        data = self.store.event_data(event_id)
        if event["kind"] == "trial":
            return self._trial_view(event_id, data)
        if event["kind"] == "case":
            return self._case_view(event_id, data)
        members = self.store.members(event_id)
        if event["kind"] == "city":
            counts = {}
            for member in members:
                counts[member["role"]] = counts.get(member["role"], 0) + 1
            named = [(self.store.neighborhood(int(hood))["name"], count)
                     for hood, count in sorted(counts.items(), key=lambda item: -item[1])[:5]]
            return texts.city_open(named), ((Button(texts.BUTTON_CITY, f"city:{event_id}"),),)
        if event["state"] == "choice":
            return texts.heist_choice(data["target"], len(members)), (
                (Button(texts.BUTTON_LOYAL, f"choice:{event_id}:loyal"),
                 Button(texts.BUTTON_BETRAY, f"choice:{event_id}:betray")),)
        team = [(self._named(self.store.player(m["player_id"])), m["role"]) for m in members]
        roles = tuple(Button(texts.ROLE_NAMES[r], f"join:{event_id}:{r}") for r in ROLES)
        return texts.heist_open(data["target"], team), (roles, self._plan_button())

    def _trial_view(self, event_id, data):
        if data["type"] == "betrayal":
            suspects = [Button(self._nick(p), f"vote:{event_id}:{p}") for p in data["suspects"]]
            return texts.TRIAL_BETRAYAL, [tuple(suspects[i:i + 2])
                                          for i in range(0, len(suspects), 2)]
        action = self.store.one("SELECT * FROM actions WHERE id=?", data["action"])
        verdicts = (Button(texts.BUTTON_GUILTY, f"vote:{event_id}:1"),
                    Button(texts.BUTTON_INNOCENT, f"vote:{event_id}:0"))
        names = self._nick(data["plaintiff"]), self._nick(data["defendant"])
        if action["hidden"]:  # the victim keeps the right to a court, without the text
            return texts.lawsuit(*names, texts.STORY_HIDDEN), (verdicts,)
        return (texts.lawsuit(*names, action["story"]),
                (verdicts, (self._report_button(action["id"]),)))

    async def _post_event(self, event_id, chat_id) -> bool:
        """Show an open event in a group. False when the message did not arrive."""
        state = self.store.event(event_id)["state"]
        message_id = await self._send(chat_id, *self._view(event_id))
        if message_id is None:
            return False
        messages = self.store.event_data(event_id).get("messages", [])
        self.store.update_event_data(event_id, messages=[*messages, [chat_id, message_id]])
        now = self.store.event(event_id)["state"]
        if now != state:  # the event went on while this message was on its way
            view = (self.store.event_data(event_id)["over"],) if now == "done" else self._view(event_id)
            await self.out(Edit(chat_id, message_id, *view))
        return True

    async def _edit_event(self, event_id, text, buttons=()):
        await asyncio.gather(*(
            self.out(Edit(chat_id, message_id, text, tuple(buttons)))
            for chat_id, message_id in self.store.event_data(event_id).get("messages", [])))

    async def _end_event(self, event_id, text, buttons=()):
        """The last text of an event, also for a group that its message has not reached yet."""
        self.store.update_event_data(event_id, over=text)
        await self._edit_event(event_id, text, buttons)

    async def _flush(self, event_id):
        """Edit an event message, at most once every few seconds."""
        if self.store.event(event_id)["state"] == "done" or event_id in self._rolling:
            self._dirty.discard(event_id)
            return
        now = self.clock()
        if now - self._edited_at.get(event_id, 0) < EDIT_EVERY:
            return
        self._dirty.discard(event_id)
        self._edited_at[event_id] = now
        await self._edit_event(event_id, *self._view(event_id))

    async def _post_heist(self, hood, event_id):
        self.store.update_event_data(event_id, target=self.rng.choice(texts.HEIST_TARGETS))
        if await self._post_event(event_id, hood["chat_id"]):
            return True
        heist.unseen(self.store, event_id, self.clock())
        return False

    # ---- the clock

    async def tick(self):
        """Call every few seconds: close deadlines, then open what is due.

        The next tick may start before this one returns, because a story from the model
        takes many seconds. Every step changes the state before it first waits.
        """
        now = self.clock()
        await self._alarm(now)
        await self._tell_outages(now)
        due = self.store.all(
            "SELECT id FROM events WHERE state!='done' AND ends_at<=? ORDER BY ends_at, id", now)
        await asyncio.gather(self._end_chases(now), self._end_raids(now), self._end_fights(now),
                             self._pay_offices(now), self._tell_cases(now), self._tick_dares(now), self._tick_gone(now),
                             *(self._close(event["id"], now) for event in due))
        await asyncio.gather(*(self._flush(event_id) for event_id in list(self._dirty)))
        now = self.clock()  # the stories may have taken a while
        self._free_city_chats()
        await self._open_heists(now)
        await self._open_city(now)
        await self._night_paper(now)
        await self._tick_square(self.clock())
        await self._back_up(now)
        await self._hourly(self.clock())
        await self._daily_behavior(self.clock())

    async def _close(self, event_id, now):
        event = self.store.event(event_id)
        if event["state"] == "done" or event["ends_at"] > now or event_id in self._rolling:
            return  # another tick got here first
        self._dirty.discard(event_id)  # closing edits the message anyway
        try:
            await getattr(self, f"_close_{event['kind']}")(event_id, now)
        except Exception:  # one broken event must not stop the others
            log.exception("closing event %s failed", event_id)

    async def _close_heist(self, event_id, now):
        event = self.store.event(event_id)
        if event["state"] == "join":
            if heist.close_join(self.store, event_id, now):
                await self._edit_event(event_id, *self._view(event_id))
            else:
                await self._end_event(event_id, texts.HEIST_CANCELLED, (self._again_row(),))
            return
        target = self.store.event_data(event_id)["target"]
        chat_id = self.store.neighborhood(event["neighborhood_id"])["chat_id"]
        self._rolling.add(event_id)  # the next ticks leave it alone while the dice roll
        try:
            await self._end_event(event_id, texts.heist_rolling(target, heist.heist_odds(self.store, event_id).need))
            dice = await self._dice(chat_id)
            result = heist.resolve_heist(self.store, event_id, self.clock(), self.rng, dice)
        finally:
            self._rolling.discard(event_id)
        await self._end_event(
            event_id, f"{texts.HEIST_OVER.format(target)}\n{texts.heist_dice(result)}")
        names = {p: self._nick(p) for p in result.members}
        text = texts.heist_result(target, result, names)
        action_id = news.record(self.store, result.members[0], "heist", text,
                                result.loot if result.success else 0, now, layer=3)
        rows = [self._again_row()]
        if result.jailed:
            rows.insert(0, (Button(texts.BUTTON_ESCAPE, "escape"),))
        # The result and the court go out first: the model is slow, and the bot may be stopped.
        message_id = await self._publish(chat_id, action_id, text, *rows)
        if result.links in (3, 5, 10):
            await self._send(chat_id, texts.chain_announcement(result.links))
        if result.trial_id:
            await self._post_event(result.trial_id, chat_id)
        narration = await self.referee.narrate(HEIST_TASK, {
            "target": target, "members": list(names.values())[:10],
            "result": "success" if result.success else "fail",
            "traitors": len(result.traitors)})
        if narration:
            text = f"{text}\n\n{narration}"
            news.retell(self.store, action_id, text)
        if news.is_hidden(self.store, action_id):
            return
        if message_id is None:
            # a second chance to arrive
            await self._publish(chat_id, action_id, text, *rows)
        elif narration:
            await self.out(Edit(chat_id, message_id, text,
                                ((self._report_button(action_id),), *rows)))
        if self.news_channel_id and result.trial_id:
            await self._publish(self.news_channel_id, action_id, text)

    async def _close_trial(self, event_id, now):
        data = self.store.event_data(event_id)
        chat_id = self.store.neighborhood(self.store.event(event_id)["neighborhood_id"])["chat_id"]
        outcome = court.resolve_trial(self.store, event_id, now)
        await self._end_event(event_id, texts.TRIAL_OVER)
        if outcome.kind == "betrayal":
            name = self._nick(outcome.punished) if outcome.punished else None
            text = texts.betrayal_verdict(outcome, name)
        else:
            text = texts.lawsuit_verdict(outcome, self._nick(data["defendant"]))
        await self._send(chat_id, text, (self._again_row(),))

    async def _close_city(self, event_id, now):
        outcome = city.resolve_city(self.store, event_id, now, self.rng)
        winner, share = None, 0
        if outcome.winner is not None:
            winner = self.store.neighborhood(outcome.winner)["name"]
            share = next(iter(outcome.shares.values()))
        await self._end_event(event_id, texts.city_result(winner, share))

    def _free_city_chats(self):
        """The square and the news channel may have been neighborhoods, before their number was in .env or while
        a group moved. What is open there ends first; then that neighborhood goes on without a group."""
        self.store.run(
            "UPDATE neighborhoods SET events_on=0, chat_id=CASE WHEN EXISTS(SELECT 1 FROM events WHERE state!='done'"
            " AND neighborhood_id=neighborhoods.id) THEN chat_id END WHERE chat_id IN (?, ?)",
            self.square_id, self.news_channel_id)

    def _active_groups(self, now):
        return self.store.all(
            "SELECT * FROM neighborhoods WHERE chat_id IS NOT NULL AND events_on=1 AND active_at>?"
            " ORDER BY id", now - DAY)

    async def _open_heists(self, now):
        # Only where someone did something since the last event, so quiet groups stay quiet.
        hoods = self.store.all("SELECT * FROM neighborhoods WHERE chat_id IS NOT NULL AND"
                               " events_on=1 AND active_at>last_event_at")
        opened = [(hood, heist.open_heist(self.store, hood["id"], now)) for hood in hoods]
        await asyncio.gather(*(self._post_heist(hood, event_id)
                               for hood, event_id in opened if event_id))

    async def _open_city(self, now):
        if now - float(self.store.meta_get("city_at") or 0) < DAY:
            return
        hoods = self._active_groups(now)
        if len(hoods) < 2:
            return
        event_id = city.open_city_event(self.store, now)
        if not event_id:
            return
        self.store.meta_set("city_at", now)
        await asyncio.gather(*(self._post_event(event_id, h["chat_id"]) for h in hoods))
