"""Whether Telegram can be reached, and the outages that the owner hears about."""

import logging

from hergomesh.link import NOTICE_AFTER, OFF_NOTICE_AFTER, Link
from hergomesh.store import Store


class Clock:
    now = 100_000.0

    def __call__(self):
        return self.now


def linked(store=None):
    clock = Clock()
    link = Link(store or Store(":memory:"), clock)
    link.started()
    return link, clock


def test_an_outage_is_kept_with_its_start_and_end_until_it_is_told():
    link, clock = linked()
    link.lost(OSError("no route"))
    assert link.down
    clock.now += 3600
    link.lost(OSError("no route"))
    link.reached()
    assert not link.down
    assert link.outages() == [[100_000.0, 103_600.0]]
    link.told(link.outages())
    assert link.outages() == []


def test_a_blip_is_not_an_outage():
    link, clock = linked()
    link.lost(OSError("reset"))
    clock.now += NOTICE_AFTER - 1
    link.reached()
    assert link.outages() == []


def test_an_outage_that_was_not_told_survives_a_restart():
    store = Store(":memory:")
    link, clock = linked(store)
    clock.now += 3600
    link.reached()
    assert Link(store, clock).outages() == [[100_000.0, 103_600.0]]


def test_the_time_the_bot_was_off_is_an_outage_but_a_quick_restart_is_not():
    store = Store(":memory:")
    _, clock = linked(store)
    clock.now += OFF_NOTICE_AFTER - 1
    again = Link(store, clock)
    again.started()
    assert again.outages() == []
    began = clock.now
    clock.now += OFF_NOTICE_AFTER
    again = Link(store, clock)
    again.started()
    assert again.outages() == [[began, clock.now]]


def test_the_first_start_ever_is_not_an_outage():
    link, _ = linked()
    assert link.outages() == []


def test_a_run_of_failures_is_logged_once(caplog):
    link, _ = linked()
    caplog.set_level(logging.INFO)
    for _ in range(50):
        link.lost(OSError("no route"))
    assert [r.levelname for r in caplog.records] == ["WARNING"]


def test_the_library_is_quiet_about_an_outage_and_about_nothing_else():
    link, _ = linked()

    def record(level):
        return logging.LogRecord("aiogram.dispatcher", level, "", 0, "x", (), None)

    assert link.filter(record(logging.ERROR))  # a Conflict, for example: Telegram did answer
    link.lost(OSError("no route"))
    assert not link.filter(record(logging.ERROR)) and not link.filter(record(logging.WARNING))
    assert link.filter(record(logging.INFO))
    link.reached()
    assert link.filter(record(logging.ERROR))
