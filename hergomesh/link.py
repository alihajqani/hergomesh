"""Whether Telegram can be reached, and the outages that the owner has not heard about yet.

Nobody can be told while the bot is offline or off, so each outage waits in the database until
the notice about it is delivered.
"""

import json
import logging
import time

log = logging.getLogger(__name__)

NOTICE_AFTER = 60  # seconds; shorter breaks happen many times a day and heal by themselves
OFF_NOTICE_AFTER = 600  # seconds the bot may be off, for a restart, without a notice
SAVE_EVERY = 60  # seconds between two notes of the last contact in the database
KEPT = 20  # outages that wait for the owner


class Link:
    def __init__(self, store, clock=time.time):
        self.store = store
        self.clock = clock
        self.down = False
        self._contact = self._saved = None  # when Telegram last answered; when that was saved

    def started(self):
        """Telegram answered for the first time since the program started."""
        last = self.store.meta_get("telegram_at")
        self._contact = float(last) if last is not None else None
        self._answered(OFF_NOTICE_AFTER)

    def reached(self):
        """Telegram answered, even if the answer was a refusal."""
        if self.down:
            self.down = False
            log.info("Telegram can be reached again")
        self._answered(NOTICE_AFTER)

    def lost(self, error):
        """A request got no answer. Only the first of a run is logged."""
        if not self.down:
            self.down = True
            log.warning("Telegram cannot be reached: %s", error)

    def _answered(self, allowed):
        now = self.clock()
        if self._contact is not None and now - self._contact >= allowed:
            self._keep([*self.outages(), [self._contact, now]][-KEPT:])
        self._contact = now
        if self._saved is None or now - self._saved >= SAVE_EVERY:
            self._saved = now
            self.store.meta_set("telegram_at", now)

    def _keep(self, outages):
        self.store.meta_set("outages", json.dumps(outages))

    def outages(self) -> list:
        """The [start, end] of each outage that the owner has not heard about."""
        return json.loads(self.store.meta_get("outages") or "[]")

    def told(self, outages):
        self._keep([outage for outage in self.outages() if outage not in outages])

    def filter(self, record) -> bool:
        """For aiogram's logger, which reports every failed try of an outage: `lost` did already."""
        return not self.down or record.levelno < logging.WARNING
