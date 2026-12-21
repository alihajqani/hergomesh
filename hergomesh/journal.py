"""A record of everything that happens in the game, for the owner and for later improvement.

One JSON object per line, one file per day: what players write and tap, what the bot sends,
every request to the model, and the warnings and errors of the program. Telegram ids never go
in: a player is "بازیکن ۳ «nickname»", a group is its neighborhood. Phone numbers,
@usernames and keys are hidden.
"""

import contextvars
import json
import logging
import re
import threading
import time
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

DAY = 86400
TEXT_LIMIT = 4000  # characters of one text in the journal
MODEL_ALARM_AFTER = 3  # failed model requests in a row that the owner hears about at once
ALARMS_KEPT = 50

# Who is acting now: set when a player's message or tap comes in, so that the model requests
# it causes are theirs. Without it, the entry belongs to the city (a tick, for example).
ACTOR = contextvars.ContextVar("journal_actor", default=None)
CITY = "شهر"

_PHONE = re.compile(r"\+?\d(?:[ \-]?\d){6,}")  # \d matches Persian digits too
_USERNAME = re.compile(r"@\w{3,}")
_KEY = re.compile(r"[A-Za-z0-9_\-]{30,}")  # a bot token or an API key, in an error text


def scrub(text: str) -> str:
    return _USERNAME.sub("@…", _PHONE.sub("[شماره]", _KEY.sub("[کلید]", text)))


def _short(value, limit=TEXT_LIMIT):
    text = scrub(str(value))
    return text if len(text) <= limit else text[:limit] + "…"


class Journal:
    def __init__(self, folder, clock=time.time):
        self.folder = Path(folder)
        self.clock = clock
        self.alarms = []  # short texts the owner should hear about now
        self._failures = 0
        self._lock = threading.Lock()  # logging may write from another thread

    def _file(self, at) -> Path:
        return self.folder / time.strftime("journal-%Y-%m-%d.jsonl", time.localtime(at))

    def write(self, kind, text="", actor=None, **fields):
        at = self.clock()
        entry = {"at": at, "kind": kind, "actor": actor or ACTOR.get() or CITY,
                 "text": _short(text), **fields}
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        with self._lock:
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                with self._file(at).open("a", encoding="utf-8") as file:
                    file.write(line)
            except OSError:
                pass  # the game goes on without its record

    def alarm(self, text):
        if len(self.alarms) < ALARMS_KEPT:
            self.alarms.append(_short(text, 300))

    def model(self, task, asked, answer, seconds, ok, error=""):
        """One request to the model. A run of failures is an alarm, once per run."""
        self.write("model", task=task, asked=_short(asked), answer=_short(answer),
                   seconds=round(seconds, 1), ok=ok, error=error)
        self._failures = 0 if ok else self._failures + 1
        if self._failures == MODEL_ALARM_AFTER:
            self.alarm(f"model failed {MODEL_ALARM_AFTER} times in a row: {task}: {error}")

    def read(self, since, until) -> list:
        """The entries from `since` up to (not including) `until`, oldest first."""
        days, day = [], since
        while day < until + DAY:
            days.append(self._file(day))
            day += DAY
        found = []
        for path in dict.fromkeys(days):  # a day may come twice around a clock change
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            for line in lines:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue  # half a line, from a crash
                if since <= entry.get("at", 0) < until:
                    found.append(entry)
        return sorted(found, key=lambda entry: entry["at"])


class JournalHandler(logging.Handler):
    """Puts the program's warnings and errors in the journal; an error is also an alarm."""

    def __init__(self, journal):
        super().__init__(logging.WARNING)
        self.journal = journal
        self._inside = threading.local()

    def emit(self, record):
        if getattr(self._inside, "busy", False):
            return  # the journal itself logged something
        self._inside.busy = True
        try:
            text = record.getMessage()
            if record.exc_info and record.exc_info[1] is not None:
                error = record.exc_info[1]
                text = f"{text}: {type(error).__name__}: {error}"
            self.journal.write("log", text, actor=CITY, level=record.levelname, source=record.name)
            if record.levelno >= logging.ERROR:
                self.journal.alarm(text)
        except Exception:
            self.handleError(record)
        finally:
            self._inside.busy = False


def setup_logging(folder, journal):
    """Logs go to the terminal, to one file a day in `folder`, and (warnings up) to the journal.
    Old files are kept."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    form = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    file = TimedRotatingFileHandler(folder / "hergomesh.log", when="midnight", encoding="utf-8")
    for handler in (logging.StreamHandler(), file):
        handler.setFormatter(form)
        root.addHandler(handler)
    root.addHandler(JournalHandler(journal))
