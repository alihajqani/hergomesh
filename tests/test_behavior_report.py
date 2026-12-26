"""The PDF of the owner: when it is made, how it travels and what happens when it does not arrive."""

import asyncio

import pytest
from aiogram.methods import SendDocument
from aiohttp.test_utils import TestClient, TestServer

from hergomesh.bot.messages import Document
from hergomesh.journal import Journal
from hergomesh.web import server
from test_web import NOW, TOKEN, Town, pass_for

pytest.importorskip("fpdf")
DAY = 86400
OWNER = 1
MORNING = 20 * DAY + 6 * 3600  # after 09:00 in Tehran


def city(folder, now=19 * DAY + 100):
    town = Town()
    town.now = now
    town.app.owner_id = OWNER
    town.app.journal = Journal(folder, clock=lambda: town.now)
    town.app.out = town.app._journaled(town.stages)
    return town


def files(town):
    return [m for m in town.telegram.sent if isinstance(m, Document)]


async def play(town, tg_id=20):
    await town.app.private_message(tg_id, "/me")
    await (await town.app.callback(tg_id, tg_id, "gym")).after


def test_the_day_before_is_sent_once_in_the_morning(tmp_path):
    async def run():
        town = city(tmp_path)
        await play(town)
        for town.now in (20 * DAY + 3600, MORNING, MORNING + 10, MORNING + 2 * 3600):
            await town.app._daily_behavior(town.now)
        assert [(m.chat_id, m.name, m.data[:4], m.url) for m in files(town)] == \
            [(OWNER, "behavior-1970-01-20.pdf", b"%PDF", None)]

    asyncio.run(run())


def test_a_day_without_players_sends_nothing(tmp_path):
    town = city(tmp_path)
    asyncio.run(town.app._daily_behavior(MORNING))
    assert not files(town) and town.store.meta_get("behavior_day") == "19"


def test_a_file_that_does_not_arrive_is_tried_again_and_told_once(tmp_path):
    async def run():
        town = city(tmp_path)
        await play(town)
        delivered = []

        async def lost(message):
            delivered.append(message)
        town.app._direct = lost
        for hour in range(4):
            await town.app._daily_behavior(MORNING + hour * 3600)
            await town.app._daily_behavior(MORNING + hour * 3600 + 3)
        assert len(delivered) == 4 and len(town.app.journal.alarms) == 1
        assert town.store.meta_get("behavior_day") is None

    asyncio.run(run())


def test_the_owner_asks_for_it_and_hears_when_there_is_nothing(tmp_path):
    async def run():
        town = city(tmp_path, NOW)
        await town.app.private_message(OWNER, "/behavior")  # asking is not playing
        assert not files(town) and "فایلی نساختم" in town.telegram.sent[-1].text
        await play(town)
        for arg in ("", " 7", " 999999999", " x"):
            await town.app.private_message(OWNER, f"/behavior{arg}")
        assert len(files(town)) == 4
        await town.app.private_message(20, "/behavior")  # not the owner
        assert len(files(town)) == 4

    asyncio.run(run())


def test_the_web_app_serves_the_file_under_an_address_for_a_short_time(tmp_path):
    async def run():
        town = city(tmp_path, NOW)
        web = server.application(town.app, town.stages, TOKEN)
        async with TestClient(TestServer(web)) as client:
            path = town.app.share("a.pdf", b"%PDF-x")
            reply = await client.get(path)
            assert (reply.status, await reply.read(), reply.headers["Cache-Control"]) == (200, b"%PDF-x", "no-store")
            assert (await client.get(path.replace("a.pdf", "b.pdf"))).status == 404
            assert (await client.get("/shared/guess/a.pdf")).status == 404
            town.now += server.SHARED_FOR
            assert (await client.get(path)).status == 404
        await play(town)
        await town.app.private_message(OWNER, "/behavior")
        assert files(town)[-1].url.startswith("/shared/")

    asyncio.run(run())


@pytest.mark.parametrize("url", [None, "https://game.example/shared/k/a.pdf"])
def test_telegram_gets_the_address_or_else_the_bytes(url):
    from test_square_telegram import deliver
    session, _ = deliver(Document(5, "a.pdf", b"%PDF", "گزارش", url))
    [method] = session.of(SendDocument)
    assert method.caption == "گزارش"
    assert method.document == url if url else method.document.filename == "a.pdf"


def test_the_funnel_is_in_the_pdf_only_when_somebody_got_the_intro(monkeypatch):
    from hergomesh import behavior, behavior_pdf
    titles = []
    monkeypatch.setattr(behavior_pdf._Page, "title", lambda self, text, rows=3: titles.append(text))
    for entries in ([], [{"at": 1.0, "kind": "intro", "actor": "بازیکن ۱ «گربه»", "text": "offered"}]):
        titles.clear()
        assert behavior_pdf.draw(behavior.study(entries, {}, 0, 100)).startswith(b"%PDF")
        assert ("معرفی تازه‌واردها" in titles) == bool(entries)
