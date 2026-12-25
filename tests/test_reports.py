"""The journal of everything that happens, the hourly report and the alarms for the owner."""

import threading

from hergomesh.bot import texts as words
from hergomesh.bot.controller import Send
from hergomesh.journal import ACTOR, Journal
from hergomesh.link import Link
from test_controller import Town

OWNER = 1
PLAYER = 777000111  # long enough to notice if a Telegram id leaks into the journal
HOUR = 3600


def journaled(tmp_path, **options):
    clock = {}
    town = Town(journal=Journal(tmp_path, lambda: clock["town"].now), **options)
    clock["town"] = town
    return town


def entries(town):
    return town.app.journal.read(0, town.now + 1)


def to_owner(sent):
    return [m.text for m in sent if isinstance(m, Send) and m.chat_id == OWNER]


def test_what_a_player_writes_and_what_the_bot_answers_are_kept_without_telegram_ids(tmp_path):
    town = journaled(tmp_path)
    town.dm(PLAYER, "/start")
    nickname = town.store.player_by_tg(PLAYER)["nickname"]
    kept = entries(town)
    assert kept[0]["kind"] == "player" and kept[0]["text"] == "/start"
    assert kept[0]["actor"] == f"بازیکن ۱ «{nickname}»"
    assert any(e["kind"] == "bot" and e["actor"] == kept[0]["actor"] for e in kept)
    files = "".join(path.read_text(encoding="utf-8") for path in tmp_path.iterdir())
    assert str(PLAYER) not in files


def test_a_tap_is_kept_with_the_words_on_its_button(tmp_path):
    town = journaled(tmp_path)
    town.dm(PLAYER, "/me")
    message_id = len(town.sent)
    town.tap(PLAYER, "gym", chat=PLAYER, message_id=message_id)
    taps = [e for e in entries(town) if e["kind"] == "tap"]
    assert [(e["text"], e["data"]) for e in taps] == [(words.BUTTON_GYM, "gym")]


def test_a_model_call_belongs_to_the_player_who_caused_it(tmp_path):
    town = journaled(tmp_path)
    acting = []
    town.referee.during = lambda: acting.append(ACTOR.get())
    town.dm(PLAYER, "/start")
    town.dm(PLAYER, "می‌خوام از بانک دزدی کنم")
    nickname = town.store.player_by_tg(PLAYER)["nickname"]
    assert acting and set(acting) == {f"بازیکن ۱ «{nickname}»"}


def test_every_hour_the_owner_gets_one_report_written_by_the_model(tmp_path):
    town = journaled(tmp_path, owner_id=OWNER)
    town.tick()  # the first hour starts
    town.dm(PLAYER, "می‌خوام بانک رو بزنم")
    town.referee.answers = [{"story": "یه نفر اومد بانک رو بزنه.", "notes": "همه‌چی خوبه."}]
    sent = town.tick(after=HOUR)
    reports = to_owner(sent)
    assert len(reports) == 1 and "یه نفر اومد بانک رو بزنه." in reports[0]
    _, facts = town.referee.asked[-1]
    assert "می‌خوام بانک رو بزنم" in facts["events"]
    assert to_owner(town.tick(after=10)) == []
    # The report is not part of the next report.
    assert not any("یه نفر اومد" in e["text"] for e in entries(town))


def test_an_hour_without_players_sends_nothing_and_asks_the_model_nothing(tmp_path):
    town = journaled(tmp_path, owner_id=OWNER)
    town.tick()
    asked = len(town.referee.asked)
    assert to_owner(town.tick(after=HOUR)) == []
    assert len(town.referee.asked) == asked


def test_without_the_model_the_report_is_counted_by_the_code(tmp_path):
    town = journaled(tmp_path, owner_id=OWNER)
    town.tick()
    town.dm(PLAYER, "/start")
    nickname = town.store.player_by_tg(PLAYER)["nickname"]
    reports = to_owner(town.tick(after=HOUR))
    assert len(reports) == 1 and reports[0].startswith("📋") and nickname in reports[0]


def test_the_owner_can_ask_for_the_last_hour_at_once(tmp_path):
    town = journaled(tmp_path, owner_id=OWNER)
    town.dm(OWNER, "/report")
    assert to_owner(town.sent) == [words.REPORT_EMPTY]
    town.dm(PLAYER, "/start")
    town.referee.answers = [{"story": "یه تازه‌وارد اومد.", "notes": "همه‌چی خوبه."}]
    town.dm(OWNER, "/report")
    assert "یه تازه‌وارد اومد." in to_owner(town.sent)[-1]


def test_a_player_who_writes_report_gets_the_help(tmp_path):
    town = journaled(tmp_path, owner_id=OWNER)
    town.dm(PLAYER, "/report")
    assert town.sent[-1].text == words.HELP


def test_an_error_reaches_the_owner_at_once_but_at_most_every_ten_minutes(tmp_path):
    town = journaled(tmp_path, owner_id=OWNER)
    town.app.journal.alarms.extend(["closing event 7 failed", "tick failed", "tick failed"])
    first = to_owner(town.tick())
    assert len(first) == 1 and "closing event 7 failed" in first[0] and "۲" in first[0]
    town.app.journal.alarms.append("provider llm1 failed 3 times in a row")
    assert to_owner(town.tick(after=60)) == []
    later = to_owner(town.tick(after=600))
    assert len(later) == 1 and "provider llm1" in later[0]


def losing(town, lost):
    """Telegram refuses everything while `lost` holds something."""
    arrive = town.app._direct

    async def out(message):
        return None if lost else await arrive(message)

    town.app._direct = out


def test_an_alarm_that_did_not_arrive_is_sent_again(tmp_path):
    town = journaled(tmp_path, owner_id=OWNER)
    lost = [True]
    losing(town, lost)
    town.app.journal.alarms.append("disk is full")
    assert to_owner(town.tick()) == []
    lost.clear()
    town.app.journal.alarms.append("tick failed")
    later = to_owner(town.tick(after=600))
    assert len(later) == 1 and "disk is full" in later[0] and "۱" in later[0]
    assert to_owner(town.tick(after=600)) == []


def test_an_alarm_raised_while_another_is_on_its_way_is_not_forgotten(tmp_path):
    town = journaled(tmp_path, owner_id=OWNER)
    arrive = town.app._direct

    async def out(message):
        town.app.journal.alarms.append("a second one")
        town.app._direct = arrive
        return await arrive(message)

    town.app._direct = out
    town.app.journal.alarms.append("the first one")
    assert len(to_owner(town.tick())) == 1
    assert "a second one" in to_owner(town.tick(after=600))[0]


def connected(tmp_path):
    town = journaled(tmp_path, owner_id=OWNER)
    town.app.link = Link(town.store, lambda: town.now)
    town.app.link.started()
    return town


def test_nothing_is_tried_during_an_outage_and_its_length_is_told_once_after_it(tmp_path):
    town = connected(tmp_path)
    town.app.journal.alarms.append("disk is full")
    town.app.link.lost(OSError("no route"))
    assert to_owner(town.tick(after=6946)) == []
    town.app.link.reached()
    sent = to_owner(town.tick())
    assert sum("disk is full" in text for text in sent) == 1
    assert sum("۱ ساعت و ۵۶ دقیقه" in text for text in sent) == 1
    assert to_owner(town.tick(after=600)) == []


def test_an_outage_notice_that_did_not_arrive_is_sent_again(tmp_path):
    town = connected(tmp_path)
    lost = [True]
    losing(town, lost)
    town.now += 600
    town.app.link.reached()
    assert to_owner(town.tick()) == []
    lost.clear()
    town.app.link.reached()
    assert sum("۱۰ دقیقه" in text for text in to_owner(town.tick(after=600))) == 1


def test_without_a_journal_nothing_is_reported(tmp_path):
    town = Town(owner_id=OWNER)
    town.tick()
    town.dm(PLAYER, "/start")
    assert to_owner(town.tick(after=HOUR)) == []


def test_a_group_command_belongs_to_the_group_and_names_who_wrote_it(tmp_path):
    town = journaled(tmp_path)
    town.group(PLAYER, "/top")
    hood = town.store.neighborhood_for_chat(-100)["name"]
    kept = [e for e in entries(town) if e["kind"] == "player"]
    assert kept[0]["actor"] == f"گروه محله‌ی {hood}" and kept[0]["text"] == "/top"
    assert kept[0]["by"].startswith("بازیکن ") or kept[0]["by"] == "یه تازه‌وارد"


def test_the_game_does_not_wait_while_the_report_reads_the_day(tmp_path):
    town = Town(journal=Journal(tmp_path, clock=lambda: town.now), owner_id=99)
    town.dm(1, "/start")
    readers, real = [], town.app.journal.read
    town.app.journal.read = lambda *args: readers.append(threading.current_thread()) or real(*args)
    town.run(town.app._report(town.now - 10, town.now + 10))
    assert readers and threading.main_thread() not in readers
    assert town.sent[-1].chat_id == 99
