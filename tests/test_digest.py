import asyncio
import time

from hergomesh import digest
from fakes import FakeReferee

START = time.mktime((2026, 12, 21, 14, 0, 0, 0, 0, -1))


def entry(minute, kind, actor, text="", **fields):
    return {"at": START + 60 * minute, "kind": kind, "actor": actor, "text": text, **fields}


PLAY = [
    entry(1, "player", "بازیکن ۱ «گربه»", "می‌خوام بانک رو بزنم"),
    entry(2, "player", "بازیکن ۲ «شیر»", "/start"),
    entry(2, "bot", "بازیکن ۱ «گربه»", "شانست ۵۸٪ شد. " + "خیلی " * 200),
    entry(3, "dice", "بازیکن ۱ «گربه»", "۴"),
    entry(3, "tap", "بازیکن ۱ «گربه»", "🥷 کش برو"),
    entry(4, "model", "بازیکن ۱ «گربه»", "", task="داوری نقشه", asked="{}", answer="{}",
          seconds=21.5, ok=True),
    entry(5, "model", "بازیکن ۱ «گربه»", "", task="داستان", asked="{}", answer="",
          seconds=25.0, ok=False, error="TimeoutError"),
    entry(6, "log", "شهر", "provider llm1 failed: TimeoutError", level="WARNING"),
    entry(7, "log", "شهر", "provider llm1 failed: TimeoutError", level="WARNING"),
]


def test_the_transcript_groups_lines_by_who_and_keeps_their_order():
    text = digest.transcript(PLAY)
    cat, lion = text.index("بازیکن ۱ «گربه»"), text.index("بازیکن ۲ «شیر»")
    assert cat < lion
    cat_part = text[cat:lion]
    assert cat_part.index("می‌خوام بانک رو بزنم") < cat_part.index("شانست") < cat_part.index("کش برو")
    assert "۱۴:۰۱" in cat_part
    # The same warning twice is one line with its count.
    assert text.count("provider llm1 failed") == 1 and "۲ بار" in text


def test_a_brief_keeps_what_players_wrote_and_fits_the_limit():
    many = PLAY + [entry(10 + n, "bot", f"بازیکن {n}", "متن ربات " * 100) for n in range(60)]
    short = digest.brief(many, limit=4000)
    assert len(short) <= 4000
    assert "می‌خوام بانک رو بزنم" in short
    assert "۲ بار جواب نداد" not in short  # failures are counted, not listed
    assert "۱ بار جواب نداد" in short


def test_an_hour_with_only_the_city_working_is_not_play():
    assert digest.has_play(PLAY)
    assert not digest.has_play([e for e in PLAY if e["kind"] in ("model", "log", "bot")])


def test_the_report_is_the_model_explaining_the_hour():
    referee = FakeReferee()
    referee.answers = [{"story": "بازیکن ۱ رفت بانک رو بزنه و گیر افتاد.", "notes": "💡 راهنما بهتر بشه."}]
    text = asyncio.run(digest.report(referee, PLAY, START, START + 3600))
    assert text.startswith("📋") and "۱۴:۰۰" in text and "۱۵:۰۰" in text
    assert text.index("بازیکن ۱ رفت بانک رو بزنه و گیر افتاد.") < text.index("💡 راهنما بهتر بشه.")
    prompt, facts = referee.asked[0]
    assert "می‌خوام بانک رو بزنم" in facts["events"]
    assert referee.options[0]["timeout"] >= 60


def test_without_an_answer_from_the_model_the_code_counts_what_happened():
    text = asyncio.run(digest.report(FakeReferee(), PLAY, START, START + 3600))
    assert text.startswith("📋")
    assert "بازیکن ۱ «گربه»" in text and "بازیکن ۲ «شیر»" in text
    assert "provider llm1 failed" in text
    assert len(text) <= digest.TELEGRAM_LIMIT


def test_a_long_story_is_cut_but_the_problems_and_suggestions_stay():
    referee = FakeReferee()
    referee.answers = [{"story": "گربه رفت بانک و گیر افتاد.\n" * 300, "notes": "💡 راهنما بهتر بشه."}]
    text = asyncio.run(digest.report(referee, PLAY, START, START + 3600))
    assert len(text) <= digest.TELEGRAM_LIMIT and text.endswith("💡 راهنما بهتر بشه.")
    assert "گیر افتاد.\n…" in text  # after a whole line


def test_a_line_of_a_group_says_who_did_it():
    tap = entry(1, "tap", "گروه محله‌ی بازار", "🤝 وفادار", by="بازیکن ۲ «شیر»")
    assert "👆 زد (بازیکن ۲ «شیر»): 🤝 وفادار" in digest.transcript([tap])


def test_the_export_for_an_ai_keeps_every_text_whole_with_its_date():
    long = "خیلی " * 200
    play = PLAY + [entry(8, "model", "بازیکن ۱ «گربه»", "", task="داستان", asked='{"plan": "x"}',
                         answer=long, seconds=9.0, ok=True)]
    text = digest.export(play)
    assert text.startswith("# ")
    assert "۱۲/۲۱ ۱۴:۰۱" in text
    assert long.strip() in text and "شانست ۵۸٪ شد. " + "خیلی " * 199 in text
    assert '{"plan": "x"}' in text
    assert digest.export([]) == "# دفتر بازی\n\nچیزی ثبت نشده."


def test_every_player_and_every_note_gets_its_own_paragraph():
    referee = FakeReferee()
    referee.answers = [{"story": ["گربه باخت.", "شیر برد."], "notes": ["😕 هیچ‌کس.", "💡 هیچی."]}]
    text = asyncio.run(digest.report(referee, PLAY, START, START + 3600))
    assert text.endswith("گربه باخت.\n\nشیر برد.\n\n😕 هیچ‌کس.\n\n💡 هیچی.")
