"""The hourly report for the owner, and the readable transcript of the journal.

The owner did not write the code, so the model tells the hour as a story in plain Persian:
who wanted what, what they did, how it ended, where someone got lost, what broke. Without an
answer from the model, the code counts what happened instead.
"""

import json
import statistics
import time
from collections import Counter

from hergomesh.game.rules import fa

HOUR = 3600
TELEGRAM_LIMIT = 4096
BRIEF_LIMIT = 12000  # characters of the hour that the model reads
REPORT_SECONDS = 120
TASK = "گزارش ساعتی"
PLAY = {"player", "tap"}
PLAYER_TEXT = 500  # what a player wrote is never cut shorter than this
LABELS = {"player": "🙋 نوشت", "tap": "👆 زد", "bot": "🤖 ربات",
          "edit": "🤖 ربات (پیام قبلی رو عوض کرد)", "popup": "💬 پنجره‌ی کوچیک",
          "dice": "🎲 تاس", "model": "🧠 مدل", "page": "📱 مینی‌اپ", "intro": "🎬 معرفی",
          "block": "⛔️ ربات رو بلاک کرد", "unblock": "✅ بلاک رو برداشت"}

PROMPT = """تو دستیار صاحب یه بازی متنی تلگرامی به اسم «هرج‌ومرج» هستی. صاحب بازی برنامه‌نویس نیست و کد رو خودش ننوشته. هر ساعت اتفاق‌های اون ساعت رو برات می‌فرستیم و تو براش تعریف می‌کنی که چی شد.

ورودی:
- from و to: ساعت شروع و آخر.
- events: برای هر بازیکن یا گروه، به ترتیب زمان: بازیکن چی نوشت یا کدوم دکمه رو زد، ربات چی جواب داد، تاس‌ها چی اومد. بعدش آمار درخواست‌ها به مدل زبانی (همون هوش مصنوعی‌ای که نقشه‌ها رو داوری می‌کنه و داستان می‌نویسه)، و آخرش هشدارها و خطاهای برنامه.

گزارش دو بخش داره.
تو story:
۱. برای هر بازیکن یا گروه، یه متن جدا که با اسمش شروع بشه، مثل تعریف یه ماجرا (تا پنج نفر دو سه جمله، بیشتر از پنج نفر فقط یه جمله برای هر کدوم): می‌خواست چی کار کنه، چی کار کرد، آخرش چی شد. «اول ... بعد ... آخرش ...». اسم‌ها رو همون‌جوری که اومده بنویس. تو گروه، اسم توی پرانتز کسیه که اون کار رو کرده.
تو notes:
۲. جاهایی که بازیکن گیج شده یا بازی بد کار کرده: یه چیز رو چند بار نوشته، جواب ربات به حرفش نمی‌خورده، وسط کار ول کرده، یا یه دکمه رو پشت هم زده.
۳. هشدارها و خطاها به زبون ساده: چی شد و برای بازیکن چه معنی‌ای داشت. اگه مدل کند بوده یا جواب نداده، بگو چند بار و بازیکن به‌جاش چی دیده.
۴. آخر سر، حداکثر سه پیشنهاد کوتاه و مشخص برای بهتر شدن بازی، فقط اگه از همین اتفاق‌ها درمیاد.

قانون‌ها:
- فارسی محاوره‌ای و ساده، بدون اصطلاح برنامه‌نویسی. اگه مجبور شدی یه چیز فنی رو بگی، تو یه جمله توضیحش بده.
- فقط چیزی رو بگو که تو ورودی هست. چیزی از خودت نساز. جایی که معلوم نیست، بنویس «معلوم نیست».
- عددها فارسی. ستاره و # و علامت‌های قالب‌بندی ننویس، تلگرام نشونشون نمی‌ده. هر متن notes با یه ایموجی شروع بشه.
- story زیر ۲۰۰۰ حرف و notes زیر ۱۰۰۰ حرف. اگه اتفاق‌ها زیاده، مهم‌ترهاش رو بگو.

خروجی فقط یه JSON: {"story": ["یه متن برای هر بازیکن یا گروه", "..."], "notes": ["😕 ...", "⚠️ ...", "💡 ..."]}"""


def clock(at, dates=False) -> str:
    return fa(time.strftime("%m/%d %H:%M" if dates else "%H:%M", time.localtime(at)))


def has_play(entries) -> bool:
    """Did any player do something? The city alone is no reason for a report."""
    return any(entry["kind"] in PLAY for entry in entries)


def _cut(text, width):
    return text if width is None or len(text) <= width else text[:width] + "…"


def _line(entry, width, dates):
    kind = entry["kind"]
    if kind == "model":
        state = "" if entry.get("ok") else f"، جواب نداد: {entry.get('error', '')}"
        text = (f"({entry.get('task', '')}، {fa(entry.get('seconds', 0))} ثانیه{state})\n"
                f"   پرسید: {_cut(entry.get('asked', ''), width)}\n"
                f"   جواب: {_cut(entry.get('answer', ''), width)}")
    else:
        text = _cut(entry["text"], PLAYER_TEXT if kind in PLAY else width)
    who = f" ({entry['by']})" if entry.get("by") else ""  # in a group: the player
    return f"{clock(entry['at'], dates)} {LABELS.get(kind, kind)}{who}: {text}"


def _model_calls(entries):
    return [e for e in entries if e["kind"] == "model" and e.get("task") != TASK]


def model_summary(entries) -> str:
    calls = _model_calls(entries)
    if not calls:
        return ""
    failed = sum(not call.get("ok") for call in calls)
    seconds = [call.get("seconds", 0) for call in calls]
    return (f"🧠 مدل: {fa(len(calls))} بار ازش پرسیده شد، {fa(failed)} بار جواب نداد."
            f" زمان جواب: معمولا {fa(round(statistics.median(seconds)))} ثانیه،"
            f" کندترین {fa(round(max(seconds)))} ثانیه.")


def problems(entries, most=None) -> str:
    """The program's warnings and errors, the same one counted once."""
    counts = Counter(entry["text"] for entry in entries if entry["kind"] == "log")
    if not counts:
        return ""
    lines = [text if n == 1 else f"{text} ({fa(n)} بار)" for text, n in counts.most_common(most)]
    return "⚠️ هشدارها و خطاهای برنامه:\n" + "\n".join(lines)


def transcript(entries, width=None, models=True, dates=False) -> str:
    """Everyone's lines in the order things happened, one person after another.

    `width` cuts the bot's texts (0 leaves them out); what players wrote stays. Without
    `models`, the model's requests are counted instead of listed."""
    people = {}
    for entry in entries:
        if entry["kind"] == "log" or (entry["kind"] in ("page", "intro") and not models) or (entry["kind"] == "model" and (not models or entry.get("task") == TASK)):
            continue
        if width == 0 and entry["kind"] not in PLAY | {"dice"}:
            continue
        people.setdefault(entry["actor"], []).append(_line(entry, width, dates))
    parts = [f"━━ {actor}\n" + "\n".join(lines) for actor, lines in people.items()]
    if not models:
        parts.append(model_summary(entries))
    parts.append(problems(entries))
    return "\n\n".join(part for part in parts if part)


def brief(entries, limit=BRIEF_LIMIT) -> str:
    """The hour, short enough for the model: the bot's texts are cut until it fits."""
    for width in (300, 120, 40, 0):
        text = transcript(entries, width, models=False)
        if len(text) <= limit:
            return text
    return text[:limit - 1] + "…"


def plain(entries) -> str:
    """What the code can tell without the model: who did how much, and what broke."""
    lines = ["(مدل جواب نداد، این گزارش رو خود برنامه شمرده.)"]
    people = {}
    for entry in entries:
        if entry["kind"] in PLAY | {"bot", "edit", "dice"}:
            people.setdefault(entry["actor"], Counter())[entry["kind"]] += 1
            if entry["kind"] == "player":
                people[entry["actor"]]["last"] = entry["text"]
    for actor, count in people.items():
        line = (f"• {actor}: {fa(count['player'])} پیام، {fa(count['tap'])} دکمه،"
                f" {fa(count['bot'] + count['edit'])} جواب ربات، {fa(count['dice'])} تاس")
        if count["last"]:
            line += f"\n   آخرین حرفش: «{_cut(count['last'], 80)}»"
        lines.append(line)
    lines += [model_summary(entries), problems(entries, most=10)]
    return "\n\n".join(line for line in lines if line)


def _paragraphs(value) -> str:
    """The model gives a list, one text for each player or note; a plain text is fine too."""
    parts = value if isinstance(value, list) else [value]
    return "\n\n".join(part.strip() for part in parts if isinstance(part, str) and part.strip())


def _parse(content):
    data = json.loads(content[content.find("{"):content.rfind("}") + 1])
    story, notes = _paragraphs(data.get("story")), _paragraphs(data.get("notes"))
    if not story:
        raise ValueError("no report")
    return story, fit(notes, TELEGRAM_LIMIT // 2)


def fit(text, limit=TELEGRAM_LIMIT) -> str:
    """The text, cut after a whole line if it is too long."""
    if len(text) <= limit:
        return text
    return text[:limit - 2].rpartition("\n")[0] + "\n…" if "\n" in text[:limit - 2] else text[:limit - 1] + "…"


async def report(referee, entries, since, until) -> str:
    """One message for the owner about the entries from `since` to `until`."""
    head = f"📋 گزارش ساعت {clock(since)} تا {clock(until)}"
    answer = await referee.ask(PROMPT, {"from": clock(since), "to": clock(until),
                                        "events": brief(entries)},
                               _parse, max_tokens=2000, temperature=0.4,
                               timeout=REPORT_SECONDS, task=TASK)
    if not answer or not isinstance(answer[0], tuple):  # no model, or it would not read the hour
        return fit(f"{head}\n\n{plain(entries)}")
    story, notes = answer[0]  # a long hour shortens the story, never the problems and suggestions
    return f"{fit(f'{head}\n\n{story}', TELEGRAM_LIMIT - len(notes) - 2)}\n\n{notes}".strip()


EXPORT_NOTE = ("هر بخش یه بازیکن یا یه گروهه، به ترتیب زمان. «نوشت» و «زد» کار بازیکنه، «ربات» جواب بازی،"
               " «مدل» درخواست به هوش مصنوعی‌ای که داوری می‌کنه و داستان می‌نویسه. آیدی تلگرام و شماره‌ها حذف شدن.")


def export(entries) -> str:
    """The whole journal as one readable text, to give to an AI that improves the game."""
    if not entries:
        return "# دفتر بازی\n\nچیزی ثبت نشده."
    head = f"# دفتر بازی، {clock(entries[0]['at'], True)} تا {clock(entries[-1]['at'], True)}"
    return f"{head}\n\n{EXPORT_NOTE}\n\n{transcript(entries, dates=True)}\n"
