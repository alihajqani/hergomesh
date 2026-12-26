"""What is recorded about how players behave: the page, the chat and blocking."""

import asyncio

from hergomesh.journal import Journal
from test_web import NOW, Town, open_page, pass_for


def city(folder):
    town = Town()
    town.app.journal = Journal(folder, clock=lambda: town.now)
    town.app.out = town.app._journaled(town.stages)
    return town


def lines(town, *kinds):
    return [e for e in town.app.journal.read(NOW - 10, NOW + 10) if e["kind"] in kinds]


def test_the_page_records_what_was_shown_with_the_player(tmp_path):
    async def visit():
        town = city(tmp_path)
        async with open_page(town) as client:
            for what in ("open", "tab:hoods", "place:bazaar", "hide"):
                assert (await client.post("/api/seen", json={"what": what}, headers=pass_for())).status == 200
        seen = lines(town, "page")
        assert [e["text"] for e in seen] == ["open", "tab:hoods", "place:bazaar", "hide"]
        assert all(e["via"] == "page" and e["actor"].startswith("بازیکن ۱ «") for e in seen)

    asyncio.run(visit())


def test_the_page_cannot_write_its_own_words_or_flood(tmp_path):
    async def visit():
        town = city(tmp_path)
        async with open_page(town) as client:
            for what in ("tab:hack", "open\n", "سلام", 5, None):
                assert (await client.post("/api/seen", json={"what": what}, headers=pass_for())).status == 400
            answers = [(await client.post("/api/seen", json={"what": "open"}, headers=pass_for())).status
                       for _ in range(100)]
        assert len(lines(town, "page")) == 60 and answers[-1] == 429

    asyncio.run(visit())


def test_an_action_of_the_page_says_so_and_one_of_the_chat_does_not(tmp_path):
    async def visit():
        town = city(tmp_path)
        async with open_page(town) as client:
            await client.post("/api/do", json={"say": "/me"}, headers=pass_for())
            await asyncio.sleep(0.05)
        await town.app.private_message(20, "/me")
        await (await town.app.callback(20, 20, "gym")).after
        assert [e.get("via") for e in lines(town, "player", "tap")] == ["page", None, None]

    asyncio.run(visit())


def test_blocking_the_bot_is_recorded_only_for_a_player(tmp_path):
    town = city(tmp_path)
    town.app.bot_blocked(999, True)  # never played: nothing is kept about them
    town.player(20)
    town.app.bot_blocked(20, True)
    town.app.bot_blocked(20, False)
    assert [e["kind"] for e in lines(town, "block", "unblock")] == ["block", "unblock"]


def test_the_page_may_count_the_steps_of_the_intro_and_nothing_else_of_it(tmp_path):
    async def visit():
        town = city(tmp_path)
        steps = ["intro:1", "intro:8", "intro:skip:3", "intro:way:run", "intro:way:write", "intro:done"]
        async with open_page(town) as client:
            for what in steps:
                assert (await client.post("/api/seen", json={"what": what}, headers=pass_for())).status == 200
            for what in ("intro:9", "intro:skip:4", "intro:offered", "intro:way:own", "intro:"):
                assert (await client.post("/api/seen", json={"what": what}, headers=pass_for())).status == 400
        assert [e["text"] for e in lines(town, "page")] == steps

    asyncio.run(visit())
