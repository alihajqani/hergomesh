"""Numbers and pure functions of the game."""

import re
import unicodedata
from dataclasses import dataclass, field

ENERGY_MAX = 10
ENERGY_SECONDS = 1800
PLAN_COST = 2
EVENT_COST = 1
START_COINS = 500
PROTECT_SECONDS = 86400

# difficulty: (success chance in percent, reward in coins)
ODDS = {1: (85, 50), 2: (65, 120), 3: (45, 250), 4: (25, 500), 5: (10, 1200)}
# What the city pays for a quick job. Less than a prepared operation gives for the same energy;
# the rewards above are the most that a plan takes from another player.
CITY_PAY = {1: 50, 2: 120, 3: 150, 4: 500, 5: 700}

FIRST_WIN_MAX = 250  # coins, when a first plan wins only because it is the first
SIDES = 6  # every roll is two Telegram dice
LEGEND = (6, 6)  # always wins, and doubles a reward from the city
DISASTER = (1, 1)  # always loses, and ends in jail or hospital
ROB_DIFFICULTY = 3
JAIL_CHANCE = 40
JAIL_SECONDS = 1800
ESCAPE_NEED = 8  # the lowest total that gets a player out of jail
ESCAPE_PENALTY = 600  # seconds
HOSPITAL_SECONDS = 1800
TARGET_SHARE = 0.2
BOUNTY_FEE = 0.1
BOUNTY_MIN = 100
BAIL_COST = 200

HEIST_MIN = 3
JOIN_SECONDS = 180
CHOICE_SECONDS = 60
VOTE_SECONDS = 300
LINEUP = 8  # suspects in a betrayal trial; Telegram allows 100 buttons
CHAIN_SECONDS = 300
BY_HAND = 6  # a player may start a heist after a sixth of the group's gap
ROLES = ("driver", "hacker", "lookout")

CITY_POT = 3000
CITY_SECONDS = 300

_ANIMALS = ("گربه‌ی", "روباه", "کلاغ", "موش", "گرگ", "شغال", "جغد", "کفتار", "مارمولک", "خرچنگ")
_MOODS = ("مشکوک", "فراری", "بی‌اعصاب", "ناقلا", "کله‌خراب", "خوابالو", "دودره‌باز", "زرنگ",
          "ناشی", "شب‌گرد")

_LINK = re.compile(
    r"(?:https?://|www\.)\S+|(?:t|telegram)\.me/\S+|\S+\.(?:ir|com|org|net|me|io)\b\S*", re.I)
_MENTION = re.compile(r"@\w+")
# Seven digits or more with no letter between them, whatever else separates them.
_LONG_NUMBER = re.compile(r"\d(?:[\W_]*\d){6,}")
_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_PERSIAN_LETTERS = str.maketrans("يىك", "ییک")
HALF_SPACE = "\u200c"
BLANKS = "\u115f\u1160\u2800"  # letters and symbols that show nothing
# Marks for the direction of a text and other signs that show nothing. Keyboards and copied text bring them along.
# The half-space and the joiner inside an emoji stay, because they change what people see.
_UNSEEN = re.compile("[\u00ad\u061c\u180e\u200b\u200e\u200f\u202a-\u202e\u2060-\u206f\ufeff]")


def fa(number) -> str:
    return str(number).translate(_PERSIAN_DIGITS)


def normalize(text: str) -> str:
    return _UNSEEN.sub("", text).translate(_PERSIAN_LETTERS).strip()


def clean_text(text: str, limit: int = 300) -> str:
    """Remove links, mentions and long numbers, so that no contact detail is shown."""
    text = normalize(text)
    for pattern in (_LINK, _MENTION, _LONG_NUMBER):
        text = pattern.sub("", text)
    return " ".join(text.split())[:limit]


def named(nicknames):
    """A pattern that finds these nicknames in a text, but not inside a longer word. In JSON the end of a
    line is written \\n, which looks like a letter."""
    longest = sorted(nicknames, key=len, reverse=True)
    return re.compile(rf"(?:(?<![\w{HALF_SPACE}])|(?<=\\n))(?:{'|'.join(map(re.escape, longest))})(?![\w{HALF_SPACE}])")


def nickname_ok(nick: str) -> bool:
    if _UNSEEN.search(nick):
        return False  # the caller has not normalized it, and would keep the mark
    nick = normalize(nick)
    if not 2 <= len(nick) <= 20 or any(mark in nick for mark in "@#/" + BLANKS):
        return False
    if sum(c.isalnum() for c in nick) < 2 or unicodedata.normalize("NFKC", nick) != nick:
        return False
    for i, c in enumerate(nick):
        if c == HALF_SPACE:  # a normal Persian join, but only between two letters
            if not (nick[i - 1:i].isalpha() and nick[i + 1:i + 2].isalpha()):
                return False
        elif unicodedata.category(c)[0] in "CM" and not "\u064b" <= c <= "\u0655":
            return False  # control marks and invisible marks; Persian vowel signs are fine
    return clean_text(nick) == nick


def random_nickname(rng) -> str:
    return f"{rng.choice(_ANIMALS)} {rng.choice(_MOODS)} {fa(rng.randrange(10, 100))}"


def energy_now(energy: int, energy_at: float, now: float) -> tuple[int, float]:
    """Energy after refilling, and the time the next refill counts from."""
    gained = int((now - energy_at) // ENERGY_SECONDS)
    if energy >= ENERGY_MAX or energy + gained >= ENERGY_MAX:
        return ENERGY_MAX, now
    if gained <= 0:
        return energy, energy_at
    return energy + gained, energy_at + gained * ENERGY_SECONDS


# how many of the 36 throws of two dice make at least this total
_AT_LEAST = {total: sum(a + b >= total for a in range(1, 7) for b in range(1, 7)) for total in range(2, 13)}


def needed(chance: int) -> int:
    """The lowest total of two dice that wins about as often as this chance in percent.
    When two totals are as close, the player gets the easier one."""
    return min(_AT_LEAST, key=lambda total: (abs(_AT_LEAST[total] * 100 - chance * 36), total))


def odds(need: int) -> int:
    """The real chance in percent that two dice make at least `need`."""
    return round(_AT_LEAST[need] * 100 / 36)


def roll(rng) -> tuple:
    """Two dice, for when Telegram cannot roll them."""
    return 1 + rng.randrange(SIDES), 1 + rng.randrange(SIDES)


def won(dice, need: int) -> bool:
    return dice != DISASTER and (dice == LEGEND or sum(dice) >= need)


@dataclass
class Odds:
    """What a roll needs: the player sees it before the dice fall."""
    need: int
    marks: list = field(default_factory=list)  # how each obstacle of a final plan goes
    level: int = 0  # the difficulty that the referee gave a quick plan
    move: str = ""  # a step: scout or get
    about: str = ""  # what the step is about, so that the player sees how a text was understood
    open: str = ""  # the start of a story that is told in beats
    told: dict = field(default_factory=dict)  # obstacle -> the beat that is told above the dice

    @property
    def chance(self) -> int:
        return odds(self.need)


def heist_chance(members: int, all_roles: bool) -> int:
    return min(85, 30 + 5 * max(0, members - HEIST_MIN) + (15 if all_roles else 0))


def heist_loot(members: int) -> int:
    return min(2000, 200 * members)


def chain_bonus(links: int) -> int:
    """Extra reward in percent. The first success of a chain has none."""
    return min(100, 10 * max(0, links - 1))
