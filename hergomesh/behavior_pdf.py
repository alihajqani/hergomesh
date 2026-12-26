"""The behavior report as a PDF: right to left, in Vazirmatn, without emoji (the font has none)."""

import re
import time
from collections import Counter
from pathlib import Path

from hergomesh.game.rules import fa

FONTS = Path(__file__).parent / "web" / "static" / "fonts"
TEHRAN = 3 * 3600 + 1800  # Iran has no summer time
DAY = 86400
TOP = 12  # rows of a chart
MONTHS = ("ژانویه", "فوریه", "مارس", "آوریل", "مه", "ژوئن", "ژوئیه", "اوت", "سپتامبر", "اکتبر", "نوامبر", "دسامبر")
_NO_GLYPH = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200d]+ *")
FUNNEL = (("معرفی تازه‌واردها", (("offered", "دکمه رو تو چت گرفتن"), *((str(n), f"رسیدن به قاب {fa(n)}") for n in range(1, 9)),
                                  ("done", "دکمه‌ی آخر"))),
          ("معرفی: چی زدن و بعدش", (("skipped", "رد کردن"), ("run", "با کیف در می‌رم"), ("mine", "می‌گم مال خودمه"),
                                    ("write", "خودشون نوشتن"), ("chat", "تو چت جواب دادن"),
                                    ("step", "یه قدم تو عملیات برداشتن"), ("back", "یه روز دیگه هم اومدن"))))
INK, MUTE, ACCENT, PALE = (33, 37, 41), (108, 117, 125), (25, 115, 122), (232, 242, 243)


def clean(text) -> str:
    # The mark in front keeps the slash of a command on its side.
    return _NO_GLYPH.sub("", str(text)).replace("/", "\u200e/").strip()


def _tehran(at):
    return time.gmtime(at + TEHRAN)


def date(at) -> str:
    moment = _tehran(at)
    return f"{fa(moment.tm_mday)} {MONTHS[moment.tm_mon - 1]}"


def moment(at) -> str:
    return f"{date(at)}، {fa(time.strftime('%H:%M', _tehran(at)))}"


def length(seconds) -> str:
    if seconds < 60:
        return "کمتر از یه دقیقه"
    hours, minutes = divmod(round(seconds / 60), 60)
    if not hours:
        return f"{fa(minutes)} دقیقه"
    return f"{fa(hours)} ساعت" + (f" و {fa(minutes)} دقیقه" if minutes else "")


class _Page:
    def __init__(self):
        from fpdf import FPDF  # here, so that the game starts and runs without the package

        class Numbered(FPDF):
            def footer(self):
                self.set_y(-12)
                self.set_font("v", "", 8)
                self.set_text_color(*MUTE)
                self.cell(0, 6, fa(self.page_no()), align="C")

        self.pdf = pdf = Numbered()
        pdf.add_font("v", "", str(FONTS / "Vazirmatn-Regular.ttf"))
        pdf.add_font("v", "B", str(FONTS / "Vazirmatn-Bold.ttf"))
        pdf.set_text_shaping(True, direction="rtl", script="arab", language="fas")
        pdf.set_margins(14, 14, 14)
        pdf.set_auto_page_break(True, 16)
        pdf.add_page()

    def line(self, text, size=10, bold=False, color=INK, height=6):
        self.pdf.set_font("v", "B" if bold else "", size)
        self.pdf.set_text_color(*color)
        self.pdf.multi_cell(0, height, clean(text), align="R", new_x="LMARGIN", new_y="NEXT")

    def room(self, height):
        """Start a new page when this much does not fit, so that a title stays with what is under it."""
        if self.pdf.will_page_break(height):
            self.pdf.add_page()

    def title(self, text, rows=3):
        self.room(14 + rows * 7)
        self.pdf.ln(5)
        self.line(text, 13, True, ACCENT, 8)
        self.pdf.ln(1)

    def tiles(self, tiles):
        pdf, gap = self.pdf, 3
        width, height = (pdf.epw - gap * 2) / 3, 19
        for start in range(0, len(tiles), 3):
            self.room(height + gap)
            top = pdf.get_y()
            for place, (name, value) in enumerate(tiles[start:start + 3]):
                left = pdf.l_margin + (2 - place) * (width + gap)  # the first is on the right
                pdf.set_fill_color(*PALE)
                pdf.rect(left, top, width, height, style="F", round_corners=True, corner_radius=2)
                for dy, text, size, bold, color in ((3, value, 15, True, INK), (11, name, 8.5, False, MUTE)):
                    pdf.set_xy(left, top + dy)
                    pdf.set_font("v", "B" if bold else "", size)
                    pdf.set_text_color(*color)
                    pdf.cell(width, 6, clean(text), align="C")
            pdf.set_xy(pdf.l_margin, top + height + gap)

    def bars(self, counts, ordered=False):
        """A name on the right, then its bar and number, the biggest first unless they are steps in an order."""
        pdf, rows = self.pdf, list(counts.items()) if ordered else counts.most_common(TOP)
        if not rows:
            return self.line("چیزی نبوده.", color=MUTE)
        name_width, number_width = 62, 14
        room = pdf.epw - name_width - number_width
        most = max(count for _, count in rows) or 1
        for name, count in rows:
            self.room(7)
            top, right = pdf.get_y(), pdf.w - pdf.r_margin - name_width
            pdf.set_font("v", "", 9.5)
            pdf.set_text_color(*INK)
            pdf.set_xy(right, top)
            pdf.cell(name_width, 6, clean(name), align="R")
            width = room * count / most
            pdf.set_fill_color(*ACCENT)
            pdf.rect(right - 2 - width, top + 1.3, width, 3.6, style="F")
            pdf.set_xy(right - 2 - width - number_width, top)
            pdf.cell(number_width - 1, 6, fa(count), align="R")
            pdf.set_xy(pdf.l_margin, top + 6.5)

    def columns(self, labels, counts):
        """Time runs from right to left."""
        pdf, height = self.pdf, 34
        self.room(height + 12)
        top, step, most = pdf.get_y(), pdf.epw / len(labels), max(counts) or 1
        for place, (label, count) in enumerate(zip(labels, counts)):
            left = pdf.w - pdf.r_margin - (place + 1) * step
            tall = height * count / most
            pdf.set_fill_color(*ACCENT)
            pdf.rect(left + step * 0.15, top + 4 + height - tall, step * 0.7, tall, style="F")
            for y, text, color in ((top + 4 + height - tall - 4.5, fa(count) if count else "", INK),
                                   (top + 5 + height, label, MUTE)):
                pdf.set_xy(left, y)
                pdf.set_font("v", "", 7)
                pdf.set_text_color(*color)
                pdf.cell(step, 4, text, align="C")
        pdf.set_xy(pdf.l_margin, top + height + 10)

    def table(self, heads, widths, rows):
        """The first column is on the right. The headings come again on each page."""
        from fpdf.fonts import FontFace

        self.pdf.set_font("v", "", 8.5)
        self.pdf.set_text_color(*INK)
        self.pdf.set_draw_color(206, 212, 218)
        self.room(20)
        self.pdf.set_fill_color(255, 255, 255)  # a chart before may have left its color
        heading = FontFace(emphasis="BOLD", fill_color=PALE)
        with self.pdf.table(col_widths=widths[::-1], text_align="RIGHT", line_height=6, padding=(0.5, 1.5),
                            headings_style=heading) as table:
            for values in (heads, *rows):
                row = table.row()
                for value in values[::-1]:
                    row.cell(clean(value))


def draw(study) -> bytes:
    page = _Page()
    days = max(1, round((study.until - study.since) / DAY))
    span = f"{moment(study.since)} تا {moment(study.until)}"
    page.line("رفتار بازیکن‌های هرگومش", 19, True, INK, 11)
    page.line(f"{span}، به وقت تهران", 9.5, color=MUTE)
    page.pdf.ln(3)
    actions = study.chat + study.page
    on_page = sum(visit.page for visit in study.visits)
    page.tiles([("بازیکن", fa(len(study.players))), ("تازه‌وارد", fa(study.new)), ("برگشته", fa(study.returning)),
                ("سر زدن", fa(len(study.visits))), ("طول معمول هر سر زدن", length(study.median)),
                ("کار (پیام و دکمه)", fa(actions)),
                ("کارهایی که تو مینی‌اپ بوده", f"{fa(round(100 * study.page / actions) if actions else 0)}٪"),
                ("سر زدن‌هایی که مینی‌اپ داشته", fa(on_page)), ("ربات رو بلاک کردن", fa(len(study.blocked)))])
    if study.blocked:
        page.line("بلاک‌کرده‌ها: " + "، ".join(f"بازیکن {fa(n)}" for n in study.blocked), color=MUTE)

    page.title("سر زدن‌ها، به ساعت تهران", 6)
    hours = Counter(_tehran(visit.start).tm_hour for visit in study.visits)
    page.columns([fa(h) for h in range(24)], [hours[h] for h in range(24)])
    if days > 1:
        page.title("سر زدن‌ها، روز به روز", 6)
        dates = list(dict.fromkeys(date(study.since + n * DAY) for n in range(days + 1)
                                   if study.since + n * DAY < study.until))
        per_day = Counter(date(visit.start) for visit in study.visits)
        shown = [str(d.split(" ")[0]) if len(dates) > 10 else d for d in dates]
        page.columns(shown, [per_day[d] for d in dates])

    for title, counts in (("بیشتر از همه سراغ چی رفتن", study.used), ("تو مینی‌اپ چی رو دیدن", study.shown),
                          ("آخرین کار قبل از رفتن", study.last)):
        page.title(title, min(len(counts), 4) + 1)
        page.bars(counts)

    if study.intro:
        for title, steps in FUNNEL:
            page.title(title, len(steps) + 1)
            page.bars({name: len(study.intro.get(step, ())) for step, name in steps}, ordered=True)
        watched = study.intro.get("done", set()) - study.intro.get("skipped", set())
        page.line(f"بدون رد کردن تا آخر دیدن: {fa(len(watched))} نفر. «قاب ۱» یعنی صفحه واقعاً باز شد.",
                  8.5, color=MUTE)

    page.title("بازیکن‌ها")
    players = sorted(study.players.values(), key=lambda p: (-p.actions, p.number))
    if players:
        page.table(("بازیکن", "سر زدن", "کل زمان", "کار", "آخرین بار", "آخرین کار"), (24, 16, 34, 12, 40, 56),
                   [(fa(p.number) + ("، تازه" if p.new else ""), fa(len(p.visits)), length(p.seconds),
                     fa(p.actions), moment(p.visits[-1].end), p.visits[-1].last) for p in players])
    else:
        page.line("کسی نبوده.", color=MUTE)
    page.pdf.ln(4)
    page.line("تلگرام خبر نمی‌ده که کسی از چت رفت. «سر زدن» یعنی کارهای پشت سر هم یه بازیکن که بینشون نیم ساعت"
              " سکوت نباشه، و «رفتن» یعنی آخرین کارش. بستن مینی‌اپ هم همیشه به ما نمی‌رسه.", 8.5, color=MUTE, height=5)
    return bytes(page.pdf.output())
