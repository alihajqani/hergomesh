"""Where the messages of the App go while a player uses the page.

`Stages` stands between the App and Telegram. A message that a player caused from the page goes
back to the page; everything else goes on to Telegram. The App does not know the difference. When
the player closed the page in the meantime, the answer reaches them in Telegram.
"""

import asyncio
import contextvars
import random
import time
from collections import deque
from contextlib import contextmanager, nullcontext

from hergomesh.bot.messages import Document, Edit, Roll, Send
from hergomesh.game.rules import SIDES

WEB_ID = 2**50  # messages of the page have ids from here on; those of Telegram are much smaller
AWAY_AFTER = 40  # seconds without a request, after which the page counts as closed
KEPT = 100  # events of one player
FORGET_AFTER = 3600

_HERE = contextvars.ContextVar("web_stage", default=None)
_ACT = contextvars.ContextVar("web_act", default=None)  # the number that the page gave to what it asked


def plain_buttons(rows) -> list:
    """The buttons that do something in the game. Links lead out of the page, so they stay out."""
    kept = [[{"text": button.text, "data": button.data} for button in row if button.data] for row in rows]
    return [row for row in kept if row]


class Stage:
    """What the page of one player still has to show."""

    def __init__(self, tg_id, clock):
        self.tg_id = tg_id
        self.clock = clock
        self.n = 0  # the number of the newest event
        self.events = deque(maxlen=KEPT)
        self.moved = {}  # a message of the page -> the Telegram message that took its place
        self.acts = []  # what is running now
        self.polls = 0
        self.closed = False
        self.seen_at = clock()
        self._news = asyncio.Event()

    def touch(self):
        self.seen_at = self.clock()

    def present(self) -> bool:
        return not self.closed and (self.polls > 0 or self.clock() - self.seen_at < AWAY_AFTER)

    def add(self, **event):
        self.n += 1
        if _ACT.get() is not None:
            event["act"] = _ACT.get()
        self.events.append({"n": self.n, **event})
        self.wake()

    def wake(self):
        news, self._news = self._news, asyncio.Event()
        news.set()

    def since(self, after) -> list:
        """The events after this number. A page from before a restart knows a number that was not
        reached yet, so it gets everything."""
        return [event for event in self.events if event["n"] > after or after > self.n]

    async def wait(self, after, seconds) -> list:
        """The same, but wait for something new."""
        self.touch()
        self.polls += 1
        try:
            if not self.since(after) and not self.closed:
                news = self._news
                try:
                    await asyncio.wait_for(news.wait(), seconds)
                except TimeoutError:
                    pass
            self.touch()
            return self.since(after)
        finally:  # a page that hung up does not count as seen
            self.polls -= 1


class Stages:
    def __init__(self, out, rng=None, clock=time.monotonic):
        self.out = out
        self.rng = rng or random.SystemRandom()
        self.clock = clock
        self._stages = {}
        self._last_id = WEB_ID

    def stage(self, tg_id) -> Stage:
        if tg_id not in self._stages:
            now = self.clock()
            self._stages = {key: stage for key, stage in self._stages.items()
                            if stage.acts or stage.polls or now - stage.seen_at < FORGET_AFTER}
            self._stages[tg_id] = Stage(tg_id, self.clock)
        return self._stages[tg_id]

    @contextmanager
    def on(self, tg_id, touch=True, act=None):
        """What happens inside, also in tasks that start here, was done from the page."""
        stage = self.stage(tg_id)
        if touch:
            stage.touch()
        stage.acts.append(act)
        here, number = _HERE.set(stage), _ACT.set(act)
        try:
            yield stage
        finally:
            _HERE.reset(here)
            _ACT.reset(number)
            stage.acts.remove(act)

    def follow(self, tg_id):
        """For what somebody else caused: it goes to the page of this player if that is open now,
        and to Telegram if not."""
        stage = self._stages.get(tg_id)
        listening = stage is not None and stage.polls > 0 and not stage.closed
        return self.on(tg_id, touch=False) if listening else nullcontext()

    def close(self):
        """The server stops: the last answers go to Telegram."""
        for stage in self._stages.values():
            stage.closed = True
            stage.wake()

    async def __call__(self, message):
        if isinstance(message, Document):  # the page has no place for a file
            return await self.out(message)
        stage = _HERE.get()
        ours = stage is not None and message.chat_id == stage.tg_id
        from_page = isinstance(message, Edit) and message.message_id >= WEB_ID
        if ours and stage.present() and (from_page or not isinstance(message, Edit)):
            return self._show(stage, message)
        return await (self._move(stage if ours else None, message) if from_page else self.out(message))

    def _show(self, stage, message):
        if isinstance(message, Roll):
            value = 1 + self.rng.randrange(SIDES)
            stage.add(die=value)
            return value
        if isinstance(message, Send):
            self._last_id += 1
        message_id = self._last_id if isinstance(message, Send) else message.message_id
        stage.add(id=message_id, text=message.text, note=message.note, buttons=plain_buttons(message.buttons))
        return message_id

    async def _move(self, stage, edit):
        """The page is gone, so its message goes on in Telegram, as one message."""
        moved = stage.moved.get(edit.message_id) if stage else None
        if moved is not None:
            return await self.out(Edit(edit.chat_id, moved, edit.text, edit.buttons))
        sent = await self.out(Send(edit.chat_id, edit.text, edit.buttons))
        if stage and sent is not None:
            stage.moved[edit.message_id] = sent
        return sent
