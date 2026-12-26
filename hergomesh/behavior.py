"""What the journal tells about how the players behave, in the chat and on the page.

A visit is what one player does with no silence of `GAP` or longer, in both places together.
Telegram never says that somebody left, so the end of a visit is the last thing they did.
What players wrote is not copied: only what kind of thing it was.
"""

import re
import statistics
from collections import Counter
from dataclasses import dataclass, field

from hergomesh.bot import texts
from hergomesh.game.rules import fa

GAP = 30 * 60
_PLAYER = re.compile(r"^بازیکن (\d+) «")  # \d matches Persian digits, and int() reads them

# Buttons by what they are, because their words change with names and prices.
BUTTONS = {
    "accuse": "متهم کردن", "all": "چند حرکت با هم", "ask": "سؤال از مظنون", "attack": "حمله به بازیکن",
    "bail": "وثیقه", "boast": "فرستادن نتیجه‌ی معما", "bounty": "جایزه گذاشتن روی سر", "buy": "خرید",
    "calls": "پیام‌های کُری میدون", "card": "برگشتن به کارت کار", "case": "پرونده‌ها", "cell": "کار توی سلول",
    "choice": "انتخاب توی سرقت گروهی", "city": "کار دسته‌جمعی شهر", "claim": "گرفتن جایزه‌ی مأموریت",
    "coach": "تمرین با وسیله", "crack": "امتحان نقشه‌ی روز", "crew": "نوچه‌ها", "crewfree": "آزاد کردن نوچه",
    "crewlook": "فرستادن دیده‌بان نوچه", "daily": "نقشه‌ی روز", "delivery": "تنظیم روزنامه", "drop": "ول کردن کار",
    "early": "انجام نقشه به‌صورت یه حرکت", "escape": "فرار از زندان", "face": "جواب دادن به حمله",
    "fight": "دیدن دعوا", "flag": "گزارش صحنه", "free": "آزاد کردن رفیق", "go": "اجرای نقشه",
    "grab": "کش رفتن وسیله", "guard": "نگهبانی از محل", "gym": "باشگاه", "heist": "سرقت گروهی", "help": "راهنما",
    "here": "انتخاب محله", "item": "انتخاب وسیله", "job": "انتخاب کار آماده", "jobs": "لیست کارها",
    "join": "پیوستن به گروه", "leave": "حذف حساب", "leaveyes": "تأیید حذف حساب", "missions": "کارهای امروز",
    "office": "گرفتن سِمَت", "offices": "سِمَت‌ها", "open": "کار اول تازه‌وارد", "own": "گردن گرفتن",
    "paper": "روزنامه", "pick": "چیدن نقشه‌ی روز", "place": "انتخاب محل کار", "places": "محله‌های دیگه",
    "post": "وسیله‌ی نگهبانی", "privacy": "حریم خصوصی", "pursue": "دنبال کردن دزد", "quiet": "ساعت استراحت",
    "report": "گزارش داستان", "rob": "دزدی از بازیکن", "run": "فرار از پلیس", "scene": "دیدن یه کار",
    "scout": "سر و گوش آب دادن", "share": "فرستادن داستان به گروه", "shop": "بازار", "study": "زیر نظر گرفتن",
    "sue": "شکایت", "top": "پولدارها", "train": "تمرین", "undo": "پاک کردن نقشه‌ی روز", "vote": "رأی دادن",
    "watch": "نگهبان‌های من", "went": "رفتم سراغ کار", "who": "دیدن یه بازیکن", "write": "نوشتن اسم یا متن",
}
_TABS = {"city": "شهر", "hoods": "محله‌ها", "play": "بنویس", "folk": "آدم‌ها", "me": "من"}
_PLACES = {"cafe": "کافه", "hood": "محله", "gym": "باشگاه", "bazaar": "بازار", "jail": "زندان", "clinic": "درمونگاه"}
_INTRO = {"done": "معرفی، دکمه‌ی آخر"}
_STEPS = {"scout", "go", "early", "all", "gym", "train", "buy", "grab", "shop"}  # a step of an operation
_PAGE = {"open": "باز کردن مینی‌اپ", "back": "برگشتن به مینی‌اپ", "hide": "بستن مینی‌اپ", "group": "افزودن به گروه",
         "link": "لینک بیرون از صفحه"}


@dataclass
class Visit:
    player: int
    start: float
    end: float
    actions: int = 0  # what the player wrote and tapped
    page: bool = False  # the page was used
    chat: bool = False
    last: str = ""

    @property
    def seconds(self):
        return self.end - self.start


@dataclass
class Player:
    number: int
    new: bool = False
    visits: list = field(default_factory=list)

    @property
    def seconds(self):
        return sum(visit.seconds for visit in self.visits)

    @property
    def actions(self):
        return sum(visit.actions for visit in self.visits)


@dataclass
class Study:
    since: float
    until: float
    players: dict = field(default_factory=dict)  # number -> Player
    visits: list = field(default_factory=list)  # oldest first
    used: Counter = field(default_factory=Counter)  # buttons, commands and texts
    shown: Counter = field(default_factory=Counter)  # tabs and places of the page
    blocked: list = field(default_factory=list)
    # The funnel of the intro: step -> the players who took it, each once however often they watched.
    intro: dict = field(default_factory=dict)
    chat: int = 0  # actions in the chat
    page: int = 0  # actions on the page
    opened: int = 0  # times the page was opened

    @property
    def new(self):
        return sum(player.new for player in self.players.values())

    @property
    def returning(self):
        return len(self.players) - self.new

    @property
    def median(self):
        return statistics.median(visit.seconds for visit in self.visits) if self.visits else 0

    @property
    def last(self) -> Counter:
        """Where visits ended."""
        return Counter(visit.last for visit in self.visits if visit.last)


def _player(entry):
    """The number of the player who did this: in a group it is in `by`."""
    found = _PLAYER.match(entry.get("by") or entry.get("actor", ""))
    return int(found[1]) if found else None


def _wrote(text) -> str:
    if text in texts.COMMAND_OF:
        return f"کلید «{text}»"
    if text.startswith("/"):
        return f"دستور {text.split()[0].partition('@')[0].lower()}"
    return "متن آزاد"


def _page(what) -> str:
    kind, _, name = what.partition(":")
    if kind == "tab":
        return f"تب «{_TABS.get(name, name)}»"
    if kind == "place":
        return f"محل «{_PLACES.get(name, name)}»"
    if kind == "theme":
        return "عوض کردن رنگ"
    if kind == "intro":
        step, _, number = name.partition(":")
        if step == "skip":
            return f"معرفی، رد کردن تو قاب {fa(number)}"
        return _INTRO.get(name) or ("معرفی، انتخاب" if step == "way" else f"معرفی، قاب {fa(name)}")
    return _PAGE.get(what, what)


def _did(entry) -> str:
    if entry["kind"] == "player":
        return _wrote(entry.get("text", ""))
    if entry["kind"] == "page":
        return _page(entry.get("text", ""))
    name = entry.get("data", "").partition(":")[0]
    return BUTTONS.get(name, "کُری و میدون")  # the taps without a button of the menu are those of a dare


def _funnel(found, days, number, entry):
    """Count this player in the steps of the intro that the entry shows. `entries` come oldest first."""
    kind, text, data = entry["kind"], entry.get("text", ""), entry.get("data", "")
    steps = []
    if kind == "intro" or kind == "page" and text.startswith("intro:"):
        days.setdefault(number, int(entry["at"] // 86400))
        name = text.removeprefix("intro:")
        step, _, which = name.partition(":")
        steps = ["skipped"] if step == "skip" else [which] if step == "way" else [name]
    elif number in days and kind in ("player", "tap", "page"):
        action = data.partition(":")[0]
        if action == "open" and entry.get("via") != "page":
            steps.append("chat")  # answered under the message, without the pictures
        if action in _STEPS:
            steps.append("step")
        if int(entry["at"] // 86400) > days[number]:
            steps.append("back")
    for one in steps:
        found.intro.setdefault(one, set()).add(number)


def study(entries, born, since, until) -> Study:
    """What happened from `since` up to `until`. `born` says when each player, by number, was made."""
    found = Study(since, until)
    open_visits, offered_on = {}, {}  # offered_on: player -> the game day they first had the intro
    for entry in sorted(entries, key=lambda e: e["at"]):
        kind, number = entry["kind"], _player(entry)
        if number is None or not since <= entry["at"] < until:
            continue
        _funnel(found, offered_on, number, entry)
        if kind == "block":
            found.blocked.append(number)
        if kind not in ("player", "tap", "page"):
            continue
        visit = open_visits.get(number)
        if visit is None or entry["at"] - visit.end >= GAP:
            visit = open_visits[number] = Visit(number, entry["at"], entry["at"])
            found.visits.append(visit)
            player = found.players.setdefault(number, Player(number, since <= born.get(number, 0) < until))
            player.visits.append(visit)
        visit.end = entry["at"]
        on_page = entry.get("via") == "page"
        visit.page, visit.chat = visit.page or on_page, visit.chat or not on_page
        did = _did(entry)
        if kind == "page":
            found.opened += entry.get("text") == "open"
            if entry.get("text") in ("hide", "back"):
                continue  # leaving and coming back say nothing about what somebody did
            if entry.get("text") != "open" and not entry.get("text", "").startswith("intro:"):
                found.shown[did] += 1
        else:
            visit.actions += 1
            found.used[did] += 1
            if on_page:
                found.page += 1
            else:
                found.chat += 1
        visit.last = did
    return found
