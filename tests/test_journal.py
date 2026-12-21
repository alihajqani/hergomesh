import json
import logging

from hergomesh.journal import ACTOR, MODEL_ALARM_AFTER, Journal, JournalHandler, scrub

DAY = 86400


class Clock:
    def __init__(self, now=100_000.0):
        self.now = now

    def __call__(self):
        return self.now


def test_an_entry_is_kept_in_the_file_of_its_day_and_read_back(tmp_path):
    clock = Clock()
    journal = Journal(tmp_path, clock)
    journal.write("player", "می‌خوام بانک رو بزنم", actor="بازیکن ۱")
    clock.now += DAY
    journal.write("bot", "باشه", actor="بازیکن ۱")

    assert len(list(tmp_path.glob("journal-*.jsonl"))) == 2
    first = journal.read(100_000.0, 100_000.0 + 1)
    assert [(e["kind"], e["actor"], e["text"]) for e in first] == [
        ("player", "بازیکن ۱", "می‌خوام بانک رو بزنم")]
    both = journal.read(0, clock.now + 1)
    assert [e["kind"] for e in both] == ["player", "bot"]


def test_a_line_is_one_json_object_that_any_tool_can_read(tmp_path):
    journal = Journal(tmp_path, Clock())
    journal.write("tap", "🥷 کش برو", actor="بازیکن ۲", data="grab:3")
    line = next(tmp_path.glob("journal-*.jsonl")).read_text(encoding="utf-8").strip()
    entry = json.loads(line)
    assert entry["kind"] == "tap" and entry["data"] == "grab:3" and entry["at"] == 100_000.0


def test_phone_numbers_and_telegram_usernames_never_reach_the_journal(tmp_path):
    assert scrub("زنگ بزن ۰۹۱۲ ۳۴۵ ۶۷۸۹ یا 09123456789") == "زنگ بزن [شماره] یا [شماره]"
    assert scrub("به @ali_reza بگو") == "به @… بگو"
    assert scrub("۲۵۰ سکه و ۱۲ نفر") == "۲۵۰ سکه و ۱۲ نفر"  # game numbers stay
    journal = Journal(tmp_path, Clock())
    journal.write("player", "شماره‌م 123456789 هست", actor="بازیکن ۱")
    assert "123456789" not in next(tmp_path.glob("*.jsonl")).read_text(encoding="utf-8")


def test_without_an_actor_the_entry_belongs_to_whoever_is_acting_now(tmp_path):
    journal = Journal(tmp_path, Clock())
    journal.write("model", "x")
    token = ACTOR.set("بازیکن ۳")
    try:
        journal.write("model", "y")
    finally:
        ACTOR.reset(token)
    assert [e["actor"] for e in journal.read(0, 200_000)] == ["شهر", "بازیکن ۳"]


def test_a_journal_that_cannot_write_does_not_stop_the_game(tmp_path):
    blocked = tmp_path / "a-file"
    blocked.write_text("not a folder")
    journal = Journal(blocked, Clock())
    journal.write("player", "سلام")  # no error
    assert journal.read(0, 200_000) == []


def test_warnings_reach_the_journal_and_errors_also_become_an_alarm(tmp_path):
    journal = Journal(tmp_path, Clock())
    logger = logging.getLogger("hergomesh.test_journal")
    logger.propagate = False
    handler = JournalHandler(journal)
    logger.addHandler(handler)
    try:
        logger.info("just news")
        logger.warning("provider llm1 failed: TimeoutError")
        try:
            raise KeyError("boom")
        except KeyError:
            logger.exception("closing event 7 failed for chat -1001234567890")
    finally:
        logger.removeHandler(handler)
    logs = [e for e in journal.read(0, 200_000) if e["kind"] == "log"]
    assert [e["level"] for e in logs] == ["WARNING", "ERROR"]
    assert "KeyError" in logs[1]["text"] and "1234567890" not in logs[1]["text"]
    assert len(journal.alarms) == 1 and "closing event 7 failed" in journal.alarms[0]


def test_model_calls_are_kept_and_only_a_run_of_failures_raises_an_alarm(tmp_path):
    journal = Journal(tmp_path, Clock())
    journal.model("داوری نقشه", '{"plan": "x"}', '{"allowed": true}', 12.3, ok=True)
    for _ in range(MODEL_ALARM_AFTER - 1):
        journal.model("داستان", "{}", "", 25.0, ok=False, error="TimeoutError")
    journal.model("داستان", "{}", "یه داستان", 9.0, ok=True)  # the run is broken
    assert journal.alarms == []
    for _ in range(MODEL_ALARM_AFTER):
        journal.model("داستان", "{}", "", 25.0, ok=False, error="TimeoutError")
    assert len(journal.alarms) == 1
    calls = [e for e in journal.read(0, 200_000) if e["kind"] == "model"]
    assert calls[0]["task"] == "داوری نقشه" and calls[0]["seconds"] == 12.3 and calls[0]["ok"]
    assert calls[-1]["error"] == "TimeoutError"


def test_a_bot_token_or_an_api_key_in_an_error_is_hidden():
    token = "123456789:AAF" + "x" * 32
    assert scrub(f"cannot reach https://api.telegram.org/bot{token}/getMe").count("x") == 0
    assert scrub("bad key sk-" + "a1" * 20) == "bad key [کلید]"
