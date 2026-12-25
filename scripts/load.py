"""A busy hour in a big city: can the bot keep up, and does anything break?

    .venv/bin/python scripts/load.py                       # 200 players at the same time
    .venv/bin/python scripts/load.py --players 1000 --minutes 10

Nothing leaves this computer. Telegram, the players and the model are stand-ins; the game, the queue of
messages and the queue of the referee are the real ones. The players tap random buttons of the messages
they get, so this also finds screens that break. The clock is not real: it jumps to the next moment at
which something happens. The city lives in a temporary folder and is old: thousands of players and
everything they did before.

It fails when something was logged as an error, a number is wrong at the end, or players wait too long.
"""

import argparse
import asyncio
import json
import logging
import random
import statistics
import sys
import tempfile
import threading
import time
import traceback
from collections import Counter, defaultdict, deque
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter  # noqa: E402

from hergomesh import judge  # noqa: E402
from hergomesh.bot import screens, texts  # noqa: E402
from hergomesh.bot.controller import App  # noqa: E402
from hergomesh.bot.telegram import TICK_EVERY, Outbox  # noqa: E402
from hergomesh.game import body, dares, world  # noqa: E402
from hergomesh.game.rules import normalize  # noqa: E402
from hergomesh.journal import Journal, JournalHandler  # noqa: E402
from hergomesh.referee import JUDGE_PROMPT, NARRATOR_PROMPT, Provider, Referee  # noqa: E402
from hergomesh.store import Store  # noqa: E402

PROGRAM = Path(sys.modules[App.__module__].__file__).parents[1]
DAY = 86400
START = 20_812 * DAY + 17 * 3600 + 600.0  # twenty minutes before the newspaper
OWNER = 1
GROUP_LIMIT = 20  # messages a minute that Telegram takes for one group
THINKING = 20  # seconds between two things a player does, on average
FIRST_ANSWER, STUCK = 3, 0.25  # what is still good: seconds for 95 of 100 answers, and for one pause; the
# longest one comes from deleting an account, which looks for the name in every story of the city
LONG = 0.1  # a pause of so many seconds is explained in the result


class Clock(asyncio.SelectorEventLoop):
    """An event loop whose time jumps. It also measures how long the program works without a break: for
    that long nobody else gets an answer."""

    def __init__(self):
        super().__init__()
        self.now, self.pauses, self._woke = 0.0, [], time.perf_counter()
        self.why, self._seen = [], None  # (seconds, what the program was doing) of the long pauses
        self._thread = threading.get_ident()
        real = self._selector.select

        def select(timeout):
            pause, self._woke, seen = time.perf_counter() - self._woke, None, self._seen
            self.pauses.append(pause)
            if seen and pause > LONG:
                self.why.append((pause, seen))
            self._seen = None
            if timeout:  # nothing to do until then; None waits for a thread
                self.now += timeout
                timeout = 0
            events = real(timeout)
            self._woke = time.perf_counter()
            return events

        self._selector.select = select
        threading.Thread(target=self._watch, daemon=True).start()

    def time(self):
        return self.now

    def _watch(self):
        """From outside: what the program is doing when it works for long without a break."""
        while not self.is_closed():
            time.sleep(LONG / 4)
            woke = self._woke
            if woke is None or time.perf_counter() - woke < LONG or self._seen:
                continue
            calls = traceback.extract_stack(sys._current_frames()[self._thread])
            ours = [f"{Path(call.filename).name}:{call.lineno} {call.name}" for call in calls
                    if str(PROGRAM) in call.filename]
            self._seen = " > ".join(ours[-4:]) or "outside the game"


class Telegram:
    """The bot of aiogram, as far as the outbox uses it. It keeps the buttons that each chat sees."""

    def __init__(self, luck):
        self.luck = luck
        self.sent = Counter()
        self.shown = defaultdict(lambda: deque(maxlen=3))  # chat -> [message id, its buttons]
        self.asked_at, self.waits = {}, []  # when a player did something, and how long the first answer took
        self.recent = defaultdict(deque)
        self.number = 0

    async def _arrive(self, chat_id, kind):
        await asyncio.sleep(self.luck.uniform(0.05, 0.2))
        now = asyncio.get_running_loop().time()
        if chat_id < 0 and kind != "edit":
            recent = self.recent[chat_id]
            while recent and now - recent[0] > 60:
                recent.popleft()
            if len(recent) >= GROUP_LIMIT:
                self.sent["refused, group limit"] += 1
                raise TelegramRetryAfter(method=None, message="Too Many Requests", retry_after=int(61 - now + recent[0]))
            recent.append(now)
        self.sent[kind] += 1
        if chat_id in self.asked_at:
            self.waits.append(now - self.asked_at.pop(chat_id))

    @staticmethod
    def _buttons(markup):
        return [b.callback_data for row in getattr(markup, "inline_keyboard", None) or () for b in row if b.callback_data]

    async def send_message(self, chat_id, text, reply_markup=None):
        assert text and len(text) <= 4096, f"Telegram refuses this text: {len(text)} characters"
        await self._arrive(chat_id, "message")
        self.number += 1
        self.shown[chat_id].append([self.number, self._buttons(reply_markup)])
        return SimpleNamespace(message_id=self.number)

    async def send_dice(self, chat_id, emoji):
        await self._arrive(chat_id, "die")
        return SimpleNamespace(dice=SimpleNamespace(value=self.luck.randint(1, 6)))

    async def edit_message_text(self, text, chat_id=None, message_id=None, inline_message_id=None, reply_markup=None):
        assert text and len(text) <= 4096, f"Telegram refuses this text: {len(text)} characters"
        await self._arrive(chat_id or 0, "card" if inline_message_id else "edit")
        for shown in self.shown[chat_id] if chat_id else ():
            if shown[0] == message_id:
                shown[1] = self._buttons(reply_markup)
        if self.luck.random() < 0.01:
            raise TelegramBadRequest(method=None, message="Bad Request: message to edit not found")


ENDS = {"success_text": "نقشه گرفت و همه هاج و واج موندن.", "fail_text": "نقشه لو رفت و پا به فرار گذاشت."}


class Model(Referee):
    """The referee with its real queue, and answers that take as long as those of the real model."""

    def __init__(self, luck, latency, providers, **options):
        layers = [Provider(f"llm{n}", "https://nowhere.example/v1", "key", "model") for n in range(1, providers + 1)]
        super().__init__(layers, **options)
        self.luck, self.latency = luck, latency
        self.times = Counter()

    async def _send(self, provider, body, timeout):
        took = self.luck.lognormvariate(0, 0.5) * self.latency
        await asyncio.sleep(min(took, timeout))
        if took >= timeout:
            raise TimeoutError
        system, user = (message["content"] for message in body["messages"])
        return self._answer(system, user)

    def _answer(self, system, user):
        if NARRATOR_PROMPT in system:
            return "دیشب شهر خواب نداشت و همه یه چیزی برای تعریف کردن داشتن."
        if JUDGE_PROMPT in system:
            return json.dumps({"allowed": True, "kind": "theft", "difficulty": self.luck.randint(1, 4), **ENDS})
        facts = json.loads(user)
        if judge.GOAL_PROMPT in system:
            return json.dumps({"allowed": True, "goal": True, "scene": self.luck.choice(facts["city"])["id"]})
        if judge.STEP_PROMPT in system:
            move = self.luck.choice(({"move": "scout"}, {"move": "none", "reply": "فعلاً خبری نیست."},
                                     {"move": "train", "thing": {"type": "skill", "name": "زور"}}))
            return json.dumps({"allowed": True, **move, **ENDS})
        if judge.DOOR_PROMPT in system:
            return json.dumps({"allowed": True, "from": "ممد", "message": "بیا ته کوچه", "secret": "کلید زیر گلدونه"})
        if judge.OPENING_PROMPT in system:
            return json.dumps({"allowed": True, "story": "کیف رو بغل کرد و زد به کوچه."})
        return json.dumps({"allowed": True, "uses": [], "ideas": [], "idea": True, "story": ["همه بازی کردن."],
                           "notes": [], **ENDS})

    async def _ask(self, *args, **options):
        answer = await super()._ask(*args, **options)
        self.times["answered" if answer else "no model in time"] += 1
        return answer


# ---- the city before this hour

def old_city(store, luck, players, groups):
    """Months of play: more rows than the first year is likely to bring."""
    now = START
    with store.tx():
        for number in range(groups):
            store.neighborhood_for_chat(-1000 - number)
        store.run("UPDATE neighborhoods SET active_at=?, last_event_at=? WHERE chat_id IS NOT NULL", now - 3600, now - 7200)
        scene = store.one("SELECT id, card FROM scenes ORDER BY id")
        card = json.dumps({"steps": 5, "card": json.loads(scene["card"])}, ensure_ascii=False)
        story = "یه نفر با دمپایی از دیوار بالا رفت و گیر کرد. " * 6
        for tg_id in range(1, players + 1):
            joined = now - luck.uniform(2, 90) * DAY
            me = store.create_player(tg_id, f"بازیکن آزمایشی {tg_id:04}", joined, 2 + tg_id % groups)["id"]
            body.ensure(store, me, luck)
            store.run("UPDATE players SET dm=1, coins=? WHERE id=?", luck.randint(0, 5000), me)
            for day in luck.sample(range(30), 8):
                store.run("INSERT INTO seen VALUES(?,?)", me, int(now // DAY) - day)
                store.run("INSERT INTO daily VALUES(?,?,'[]','[null,null,null,null]',?,0,0,0,?)", me, int(now // DAY) - day - 1,
                          luck.randint(0, 1), now - day * DAY)
            for _ in range(20):
                at, other = now - luck.uniform(1, 90) * DAY, luck.randint(1, players)
                done = store.run("INSERT INTO actions(player_id, target_id, kind, success, delta, story, layer, created_at)"
                                 " VALUES(?,?,'theft',1,?,?,1,?)", me, other if other != me else None, luck.randint(5, 900),
                                 f"بازیکن آزمایشی {tg_id:04} {story}", at).lastrowid
                if luck.random() < 0.5:
                    store.run("INSERT INTO jobs(player_id, scene_id, state, ends_at, data, won, created_at)"
                              " VALUES(?,?,'done',?,?,1,?)", me, scene["id"], at, card, at)
                if luck.random() < 0.2 and other != me:
                    store.run("INSERT INTO fights(attacker_id, target_id, kind, state, ends_at, action_id, data, created_at)"
                              " VALUES(?,?,'prank','done',?,?,'{}',?)", me, other, at, done, at)
                if luck.random() < 0.2:
                    store.new_event("case", 2 + luck.randrange(groups), "done", at, at, {
                        "thief": me, "action": done, "suspects": [me, other], "title": "بانک", "coins": 9, "secret": False,
                        "told": True})
        people = [dares.person(store, 10**9 + n) for n in range(players)]
        for number in range(players * 5):
            at = now - luck.uniform(3, 60) * DAY
            store.run("INSERT INTO dares(inline_id, state, attacker_id, defender_id, claim, real, line, crowd, names, created_at,"
                      " ends_at, done_at) VALUES(?,'passed',?,?,'door','roof',1,1,'{}',?,?,?)", f"old-{number}",
                      luck.choice(people), luck.choice(people), at, at, at)


# ---- the players

COMMANDS = ("/daily", "/case", "/me", "/people", "/missions", "/top", "/paper", "/plan", "/dare", "/help", "/privacy", "/start")
WORDS = ("می‌خوام گاوصندوق بانک رو شبونه خالی کنم", "اول یه کم دور و بر رو می‌پام", "با لباس نظافتچی می‌رم تو",
         "از دیوار پشتی می‌رم بالا و در می‌رم", "با نگهبان رفیق می‌شم و براش چایی می‌برم")


class Player:
    def __init__(self, tg_id, app, telegram, luck, groups):
        self.tg_id, self.app, self.telegram, self.luck = tg_id, app, telegram, luck
        self.group = -1000 - tg_id % groups
        self.did = Counter()

    async def play(self, until):
        clock = asyncio.get_running_loop()
        await asyncio.sleep(self.luck.uniform(0, THINKING))
        while clock.time() < until:
            # Everybody taps on while the referee thinks, as in Telegram.
            running = asyncio.create_task(self._act())
            self.app.running.add(running)
            running.add_done_callback(self.app.running.discard)
            await asyncio.sleep(self.luck.expovariate(1 / THINKING))

    async def _act(self):
        try:
            await self.luck.choices((self._tap, self._write, self._command, self._group, self._attack, self._dare),
                                    (55, 10, 12, 12, 4, 7))[0]()
        except Exception:
            logging.exception("a player saw a broken screen")

    def _asks(self):
        self.telegram.asked_at.setdefault(self.tg_id, asyncio.get_running_loop().time())

    async def _press(self, chat_id):
        shown = [(number, data) for number, buttons in self.telegram.shown[chat_id] for data in buttons]
        if not shown:
            return await self._command()
        number, data = self.luck.choice(shown)
        if data == "leaveyes" and self.luck.random() < 0.8:
            return  # few people want to leave
        self.did[data.split(":")[0]] += 1
        popup = await self.app.callback(chat_id, self.tg_id, data, number)
        assert len(popup.text) <= 200, f"Telegram refuses this popup: {popup.text}"
        if popup.after:
            if chat_id > 0:
                self._asks()
            await popup.after

    async def _tap(self):
        await self._press(self.tg_id)

    async def _group(self):
        if self.luck.random() < 0.2:
            await self.app.group_message(self.group, self.tg_id, self.luck.choice(("/heist", "/top", "/start")))
        else:
            await self._press(self.group)

    async def _say(self, text):
        self._asks()
        await self.app.private_message(self.tg_id, text)

    async def _write(self):
        self.did["a text of their own"] += 1
        await self._say(self.luck.choice(WORDS))

    async def _command(self):
        await self._say(self.luck.choice(COMMANDS))

    async def _attack(self):
        self.did["#name"] += 1
        await self._say(f"#بازیکن آزمایشی {self.luck.randint(1, 300):04} رو با سطل آب خیس می‌کنم")

    async def _dare(self):
        name = f"Friend {self.tg_id}"
        offer = self.app.dare_offer(self.tg_id, name, "", "supergroup")
        if not offer.rows:
            return
        row, card = self.luck.choice(offer.rows), f"card-{self.tg_id}-{self.luck.random()}"
        self.did["dare"] += 1
        self.app.dare_sent(self.tg_id, card, row.id)
        for other in self.luck.sample(range(1, 300), 4):
            await asyncio.sleep(self.luck.uniform(1, 40))
            data = f"d:0:0:{self.luck.choice(('g0', 'g1', 'g2', 'v1', 'v0', 'v0', 'f'))}"
            popup = await self.app.dare_tap(other, f"Friend {other}", card, "chat", data)
            await popup.after if popup.after else None


async def hour(store, wish, luck, journal):
    clock = asyncio.get_running_loop()
    screens.time = SimpleNamespace(monotonic=clock.time, time=clock.time)
    telegram = Telegram(luck)
    model = Model(luck, wish.latency, wish.models, clock=clock.time, journal=journal)
    app = App(store, model, Outbox(telegram), "testbot", owner_id=OWNER, rng=random.Random(luck.random()),
              clock=lambda: START + clock.time(), journal=journal)
    app.inline, app.running = True, set()
    players = [Player(tg_id, app, telegram, luck, wish.groups) for tg_id in range(1, wish.players + 1)]
    until, ticks = wish.minutes * 60, []

    async def tick():
        try:
            await app.tick()
        except Exception:
            logging.exception("tick failed")

    async def ticking():
        # the last events end after the last player has gone, and a full queue of messages takes longer
        while clock.time() < until + 900 or store.busy and clock.time() < until + 3600:
            task = asyncio.create_task(tick())
            app.running.add(task)
            task.add_done_callback(app.running.discard)
            started = time.perf_counter()
            await asyncio.sleep(0)
            ticks.append(time.perf_counter() - started)
            await asyncio.sleep(TICK_EVERY)

    clock.pauses.clear()
    clock.why.clear()
    began = time.perf_counter()
    await asyncio.gather(ticking(), *(player.play(until) for player in players))
    while app.running:
        await asyncio.wait(app.running)
    return app, telegram, model, players, time.perf_counter() - began


# ---- the result

def wrong(store, app) -> list:
    """Numbers that no game may end with."""
    now = app.clock()
    checks = {
        "players with less than no coins": "SELECT COUNT(*) FROM players WHERE coins<0",
        "players with impossible energy": "SELECT COUNT(*) FROM players WHERE energy<0 OR energy>10",
        "events that nobody closed": f"SELECT COUNT(*) FROM events WHERE state!='done' AND ends_at<{now - 60}",
        "fights that nobody closed": f"SELECT COUNT(*) FROM fights WHERE state IN ('wait','ready','rolling') AND ends_at<{now - 60}",
        "raids that nobody closed": f"SELECT COUNT(*) FROM raids WHERE ends_at<{now - 60}",
        "dares that nobody closed": f"SELECT COUNT(*) FROM dares WHERE state IN ('open','guarded') AND ends_at<{now - 60}",
        "plans that are still open": "SELECT COUNT(*) FROM open_plans",
        "texts that still wait": "SELECT COUNT(*) FROM waiting",
        "goodbyes that are not finished": "SELECT COUNT(*) FROM gone WHERE erased=0",
        "players with two open jobs": "SELECT COUNT(*) FROM (SELECT 1 FROM jobs WHERE state IN ('open','chase')"
                                      " GROUP BY player_id HAVING COUNT(*)>1)"}
    found = [f"{count} {what}" for what, sql in checks.items() if (count := store.one(sql)[0])]
    return found + ([f"{len(store.busy)} players for whom the referee never answered"] if store.busy else [])


def late(values, share):
    return sorted(values)[min(len(values) - 1, int(len(values) * share))] if values else 0


class Errors(logging.Handler):
    def __init__(self):
        super().__init__(logging.ERROR)
        self.found = Counter()

    def emit(self, record):
        error = record.exc_info[1] if record.exc_info else None
        where = ""
        if error is not None:
            trace = error.__traceback__
            while trace.tb_next:
                trace = trace.tb_next
            where = f" ({Path(trace.tb_frame.f_code.co_filename).name}:{trace.tb_lineno})"
        self.found[f"{record.getMessage()}: {type(error).__name__}: {error}{where}"] += 1


def main():
    parser = argparse.ArgumentParser(description="A busy hour in a big city")
    parser.add_argument("--players", type=int, default=200, help="who play at the same time")
    parser.add_argument("--minutes", type=int, default=30)
    parser.add_argument("--groups", type=int, default=30)
    parser.add_argument("--city", type=int, default=3000, help="players of the city, with everything they did")
    parser.add_argument("--models", type=int, default=1, help="1: no backup model")
    parser.add_argument("--latency", type=float, default=14, help="seconds that the model needs")
    parser.add_argument("--seed", type=int, default=1)
    wish = parser.parse_args()
    luck, errors = random.Random(wish.seed), Errors()
    root = logging.getLogger()
    root.handlers, root.level = [errors], logging.WARNING
    with tempfile.TemporaryDirectory() as folder:
        store = Store(f"{folder}/city.db")
        world.seed(store)
        old_city(store, luck, max(wish.city, wish.players), wish.groups)
        size = Path(f"{folder}/city.db").stat().st_size / 1e6
        journal = Journal(f"{folder}/logs", clock=lambda: START + loop.time())
        root.addHandler(JournalHandler(journal))
        loop = Clock()
        app, telegram, model, players, took = loop.run_until_complete(hour(store, wish, luck, journal))
        loop.run_until_complete(loop.shutdown_default_executor())
        bad = wrong(store, app)
        loop.close()

    did = sum((player.did for player in players), Counter())
    first, longest = late(telegram.waits, 0.95), max(loop.pauses)
    asked = sum(model.times.values())
    print(f"{wish.players} players at once for {wish.minutes} minutes, in a city of {max(wish.city, wish.players)} ({size:.0f} MB)\n")
    print(f"first answer   half within {statistics.median(telegram.waits):.1f} s, 95 of 100 within {first:.1f} s, the slowest {max(telegram.waits):.0f} s")
    print(f"the processor  {100 * took / loop.now:.1f}% busy; the longest pause for everybody {1000 * longest:.0f} ms")
    for pause, seen in sorted(loop.why, reverse=True)[:5]:
        print(f"               {1000 * pause:.0f} ms: {seen}")
    print(f"Telegram       {', '.join(f'{count} {kind}' for kind, count in telegram.sent.most_common())}")
    print(f"the referee    {asked} questions, {100 * model.times['no model in time'] / max(asked, 1):.0f}% without an answer in time")
    print(f"tapped         {len(did)} kinds of buttons: {', '.join(f'{name} {n}' for name, n in did.most_common())}")
    problems = [f"{count} × {what}" for what, count in errors.found.most_common()] + bad
    if first > FIRST_ANSWER:
        problems.append(f"players wait too long for the first answer: {first:.1f} s")
    if longest > STUCK:
        problems.append(f"the bot stood still for {1000 * longest:.0f} ms")
    print("\n" + ("FAILED\n" + "\n".join(f"- {what}" for what in problems) if problems else "Everything held."))
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
