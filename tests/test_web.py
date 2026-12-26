"""The web app: who may come in, where the messages go, and what the page is told."""

import asyncio
import contextlib
import hashlib
import hmac
import json
import re
import shutil
import subprocess
from urllib.parse import urlencode

import aiohttp
import pytest
from aiohttp.test_utils import TestClient, TestServer

from fakes import Dice, FakeReferee
from hergomesh.bot import texts as words
from hergomesh.bot.controller import App
from hergomesh.bot.messages import Button, Edit, Roll, Send
from hergomesh.game import court, heist, opening, operations
from hergomesh.game.rules import ROLES
from hergomesh.store import Store
from hergomesh.web import looks, server, signin
from hergomesh.web.stage import AWAY_AFTER, WEB_ID, Stages
from hergomesh.web.state import picture

TOKEN = "42:TEST"
NOW = 100_000.0


def ticket(tg_id=20, at=NOW, token=TOKEN, **more):
    """What Telegram puts in the address of the page."""
    fields = {"auth_date": str(int(at)), "user": json.dumps({"id": tg_id, "first_name": "Ali"}), **more}
    lines = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    return urlencode(fields | {"hash": hmac.new(secret, lines.encode(), hashlib.sha256).hexdigest()})


# ---- the door

def test_a_ticket_from_telegram_gives_the_player():
    assert signin.check(ticket(20), TOKEN, NOW) == 20


@pytest.mark.parametrize("data", [
    "", "hash=00", "nonsense", ticket(token="43:OTHER"), ticket(20).replace("20", "21"),
    ticket(at=NOW - signin.VALID - 1), ticket(at=NOW + 3600), ticket().replace("hash=", "hash=%D9%A1"),
    ticket(user="[]"), ticket(user='{"id": "20"}'), ticket(user='{"id": true}'), ticket(auth_date="soon"),
])
def test_any_other_ticket_is_refused(data):
    assert signin.check(data, TOKEN, NOW) is None


# ---- where a message goes

class Telegram:
    def __init__(self):
        self.sent = []

    async def __call__(self, message):
        self.sent.append(message)
        return 3 if isinstance(message, Roll) else len(self.sent)


def scene():
    clock = [0.0]
    telegram = Telegram()
    stages = Stages(telegram, rng=Dice(1, 5), clock=lambda: clock[0])
    return stages, telegram, clock


def test_a_message_of_a_web_player_goes_to_the_page_and_others_to_telegram():
    stages, telegram, _ = scene()

    async def play():
        with stages.on(20):
            first = await stages(Send(20, "hello", ((Button("go", "go"), Button("site", url="https://x")),)))
            await stages(Send(-100, "to a group"))
            await stages(Edit(20, first, "changed"))
            assert first >= WEB_ID
        await stages(Send(20, "from a tick"))

    asyncio.run(play())
    assert [m.text for m in telegram.sent] == ["to a group", "from a tick"]
    first, second = stages.stage(20).since(0)
    assert first["text"] == "hello" and first["buttons"] == [[{"text": "go", "data": "go"}]]
    assert second["text"] == "changed" and second["id"] == first["id"] and second["n"] > first["n"]


def test_dice_of_the_page_are_rolled_here_and_shown():
    stages, telegram, _ = scene()

    async def play():
        with stages.on(20):
            return [await stages(Roll(20)) for _ in range(2)]

    assert asyncio.run(play()) == [2, 6] and not telegram.sent
    assert [event["die"] for event in stages.stage(20).since(0)] == [2, 6]


def test_an_answer_for_a_closed_page_reaches_the_player_in_telegram_once():
    """A model may answer a minute after the player left: the story must not be lost, and the
    notes of the waiting message must not become a message each."""
    stages, telegram, clock = scene()

    async def play():
        with stages.on(20):
            waiting = await stages(Send(20, "wait"))
            clock[0] += AWAY_AFTER + 1
            await stages(Edit(20, waiting, "still thinking"))
            await stages(Edit(20, waiting, "the story"))

    asyncio.run(play())
    assert [type(m) for m in telegram.sent] == [Send, Edit]
    assert telegram.sent[1] == Edit(20, 1, "the story")


def test_a_page_message_from_before_a_restart_becomes_a_telegram_message():
    stages, telegram, _ = scene()
    asyncio.run(stages(Edit(20, WEB_ID + 7, "the bot was restarted")))
    assert telegram.sent == [Send(20, "the bot was restarted")]


def test_a_page_that_is_waiting_counts_as_open():
    stages, telegram, clock = scene()

    async def play():
        stage = stages.stage(20)
        poll = asyncio.create_task(stage.wait(0, 5))
        await asyncio.sleep(0)
        clock[0] += AWAY_AFTER + 1
        with stages.on(20, touch=False):
            await stages(Send(20, "news"))
        return await poll

    assert [event["text"] for event in asyncio.run(play())] == ["news"] and not telegram.sent


# ---- the picture of the city

class Town:
    def __init__(self, store=None):
        self.store = store or Store(":memory:")
        self.now = NOW
        self.telegram = Telegram()
        self.stages = Stages(self.telegram, rng=Dice())
        self.referee = FakeReferee()
        self.app = App(self.store, self.referee, self.stages, "testbot", rng=Dice(),
                       clock=lambda: self.now, pause=self.no_pause)

    async def no_pause(self, seconds):
        pass

    def player(self, tg_id):
        return self.app._player(tg_id)[0]

    def picture(self, tg_id=20):
        return picture(self.app, self.player(tg_id))


def test_the_page_never_names_a_hidden_obstacle_or_a_secret_and_no_telegram_id():
    town = Town()
    player = town.player(777_001)
    town.player(777_002)
    group = town.store.neighborhood_for_chat(-555_123)
    town.store.run("UPDATE players SET neighborhood_id=?", group["id"])
    scene_id = next(row["id"] for row in town.store.all("SELECT id, card FROM scenes")
                    if any(o["hidden"] for o in json.loads(row["card"])["obstacles"]))
    job = operations.start(town.store, player["id"], scene_id, town.now)
    seen = picture(town.app, player)
    text = json.dumps(seen, ensure_ascii=False)
    for index, obstacle in enumerate(job.card["obstacles"]):
        assert (obstacle["name"] in text) == (index in job.seen)
        assert not any(s["text"] in text for s in obstacle["solutions"] if s["type"] == "secret")
    assert seen["job"]["more"] is True
    assert "777" not in text and "555" not in text


def test_the_news_leaves_out_hidden_stories_and_banned_players():
    town = Town()
    good, bad = town.player(20)["id"], town.player(21)["id"]
    for player, story, hidden in ((good, "shown", 0), (good, "hidden", 1), (bad, "banned", 0)):
        town.store.run("INSERT INTO actions(player_id, kind, success, delta, story, layer, hidden, created_at)"
                       " VALUES(?,'theft',1,5,?,1,?,?)", player, story, hidden, town.now)
    town.store.run("UPDATE players SET banned=1 WHERE id=?", bad)
    seen = town.picture()
    assert [item["story"] for item in seen["news"]] == ["shown"]
    assert seen["people"] == []


def test_the_offers_stay_the_same_until_the_player_plays():
    town = Town()
    assert town.picture()["offers"] == town.picture()["offers"] and len(town.picture()["offers"]) == 3


def test_a_neighbour_votes_in_the_court_from_the_page():
    town = Town()
    hood = town.store.neighborhood_for_chat(-100)
    victim, thief, judge, stranger = (town.player(n)["id"] for n in (30, 31, 32, 33))
    town.store.run("UPDATE players SET neighborhood_id=? WHERE id!=?", hood["id"], stranger)
    action = town.store.run("INSERT INTO actions(player_id, target_id, kind, success, delta, story, layer, created_at)"
                            " VALUES(?,?,'theft',1,50,'a wallet',1,?)", thief, victim, town.now).lastrowid
    event = court.open_lawsuit(town.store, victim, action, town.now)
    assert [e["id"] for e in town.picture(32)["events"]] == [event]
    assert town.picture(33)["events"] == []

    popup = asyncio.run(town.app.callback(32, 32, f"vote:{event}:1"))
    assert popup.text == words.VOTE["ok"]
    assert asyncio.run(town.app.callback(33, 33, f"vote:{event}:1")).text == words.VOTE["not_allowed"]
    assert not any(b["data"].startswith("vote") for row in town.picture(32)["events"][0]["buttons"] for b in row)


def test_a_heist_or_a_race_is_joined_only_from_the_own_neighborhood():
    """In Telegram only the group sees the buttons; a request to the page can hold any number."""
    town = Town()
    hood = town.store.neighborhood_for_chat(-100)
    town.player(20), town.player(21)
    town.store.run("UPDATE players SET neighborhood_id=? WHERE tg_id=20", hood["id"])
    event, role = heist.open_heist(town.store, hood["id"], town.now, by_hand=True), ROLES[0]
    assert asyncio.run(town.app.callback(21, 21, f"join:{event}:{role}")).text == words.CLOSED
    assert town.store.members(event) == []
    assert words.ROLE_NAMES[role] in asyncio.run(town.app.callback(20, 20, f"join:{event}:{role}")).text


def test_the_page_knows_who_never_started():
    town = Town()
    assert town.picture()["me"]["fresh"] is True
    asyncio.run(town.app.private_message(20, "/start"))
    assert town.picture()["me"]["fresh"] is True  # the story waits for an answer
    opening.finish(town.store, town.player(20)["id"], opening.WAYS[0])
    assert town.picture()["me"]["fresh"] is False
    town.store.run("INSERT INTO actions(player_id, kind, success, delta, story, layer, created_at)"
                   " VALUES(?,'theft',1,5,'x',1,?)", town.player(21)["id"], town.now)
    assert town.picture(21)["me"]["fresh"] is False


def test_the_page_gets_the_intro_until_the_opening_is_answered():
    town = Town()
    assert town.picture()["intro"] is True  # the page may be the first thing a new player sees
    opening.finish(town.store, town.player(20)["id"], opening.WAYS[0])
    assert town.picture()["intro"] is False
    town.store.run("INSERT INTO actions(player_id, kind, success, delta, story, layer, created_at)"
                   " VALUES(?,'theft',1,5,'x',1,?)", town.player(21)["id"], town.now)
    assert town.picture(21)["intro"] is False  # who played before has no story to hear


def test_a_choice_on_the_intro_is_answered_on_the_page_and_paid_once():
    """The intro taps without a message of the game under it, and shows what comes back."""
    town = Town()
    assert town.picture()["intro"]
    coins = town.player(20)["coins"]

    async def tap():
        with town.stages.on(20, act=7):
            popup = await town.app.callback(20, 20, f"open:{opening.WAYS[0]}", None)
            if popup.after:
                await popup.after
            return popup

    asyncio.run(tap())
    buttons = [b["data"] for event in town.stages.stage(20).since(0) for row in event["buttons"] for b in row]
    assert any(data.startswith("scene:") for data in buttons) and not town.telegram.sent
    assert town.player(20)["coins"] == coins + opening.PAY and town.picture()["intro"] is False
    assert asyncio.run(tap()).text == words.REFUSED["opening_done"]
    assert town.player(20)["coins"] == coins + opening.PAY


def test_the_server_has_the_files_of_the_intro():
    assert {"intro.js", "intro.css"} <= {path.name for path in server.STATIC.rglob("*") if path.suffix in server.TYPES}


# ---- the colour of the city

def test_each_player_keeps_a_colour():
    store = Store(":memory:")
    assert looks.theme(store, 1) == looks.THEMES[0]
    looks.choose(store, 1, "shab")
    looks.choose(store, 1, "anar")
    assert looks.theme(store, 1) == "anar" and looks.theme(store, 2) == looks.THEMES[0]
    with pytest.raises(ValueError):
        looks.choose(store, 1, "neon")


def test_every_colour_is_drawn_and_can_be_chosen():
    styles, script = ((server.STATIC / name).read_text() for name in ("app.css", "app.js"))
    for name in looks.THEMES:
        assert f"[data-c={name}]{{" in styles and f"{name}: [" in script


# ---- the server

@contextlib.asynccontextmanager
async def open_page(town):
    web = server.application(town.app, town.stages, TOKEN)
    async with TestClient(TestServer(web)) as client:
        yield client


def pass_for(tg_id=20, at=NOW):
    return {"Authorization": f"tma {ticket(tg_id, at)}"}


async def until_done(client, headers, after=0):
    events = []
    while not any(event.get("done") for event in events):
        async with client.get(f"/api/events?after={after}", headers=headers) as reply:
            events += (await reply.json())["events"]
            after = events[-1]["n"] if events else after
    return events


def test_the_page_is_open_to_all_but_the_game_needs_a_ticket():
    async def visit():
        town = Town()
        async with open_page(town) as client:
            page = await client.get("/")
            assert page.status == 200 and "text/html" in page.headers["Content-Type"]
            assert "script-src 'self'" in page.headers["Content-Security-Policy"]
            assert (await client.get("/app.js")).status == 200
            assert (await client.get("/../server.py")).status == 404
            for path in ("/api/state", "/api/events"):
                assert (await client.get(path)).status == 401
            assert (await client.post("/api/do", json={"tap": "scout"})).status == 401
            assert (await client.get("/api/state", headers=pass_for(at=NOW - signin.VALID - 5))).status == 401
        assert town.store.one("SELECT COUNT(*) FROM players")[0] == 0

    asyncio.run(visit())


def test_a_whole_step_is_played_on_the_page():
    async def visit():
        town = Town()
        headers = pass_for()
        async with open_page(town) as client:
            state = await (await client.get("/api/state", headers=headers)).json()
            scene_id = state["offers"][0]["id"]
            assert (await client.post("/api/do", json={"tap": f"scene:{scene_id}"}, headers=headers)).status == 200
            first = await until_done(client, headers)
            assert first[0]["note"] == words.FIRST_CARD  # the page shows the card by itself
            state = await (await client.get("/api/state", headers=headers)).json()
            assert state["job"]["title"] and state["offers"] == []

            await client.post("/api/do", json={"tap": "scout"}, headers=headers)
            events = await until_done(client, headers, first[-1]["n"])
            assert [e["die"] for e in events if "die" in e] == [4, 5]
            after = await (await client.get("/api/state", headers=headers)).json()
            assert after["me"]["energy"] == state["me"]["energy"] - operations.STEP_COST
        assert town.telegram.sent == []

    asyncio.run(visit())


def test_a_page_that_opens_again_finds_the_talk_and_the_running_work():
    async def visit():
        town = Town()
        gate = asyncio.Event()

        async def slow(*_):
            await gate.wait()
        town.app.private_message = slow
        async with open_page(town) as client:
            await client.post("/api/do", json={"say": " hi ", "act": 77}, headers=pass_for())
            state = await (await client.get("/api/state", headers=pass_for())).json()
            assert state["busy"] == [77] and state["bot"] == "testbot"
            gate.set()
            events = await until_done(client, pass_for())
            assert events[0]["me"] == "hi" and [event["act"] for event in events] == [77, 77]
            state = await (await client.get("/api/state", headers=pass_for())).json()
            assert state["busy"] == []

    asyncio.run(visit())


def test_a_closed_page_stops_counting_as_open():
    async def visit():
        town = Town()
        now = [0.0]
        town.stages.clock = lambda: now[0]
        runner = await server.start(town.app, town.stages, TOKEN, "127.0.0.1", 0)
        url = f"http://127.0.0.1:{runner.addresses[0][1]}/api/events"
        async with aiohttp.ClientSession() as session:
            poll = asyncio.create_task(session.get(url, headers=pass_for()))
            stage = town.stages.stage(20)
            while not stage.polls:
                await asyncio.sleep(0.01)
            now[0] = AWAY_AFTER + 1.0
            assert stage.present()
            poll.cancel()
            for _ in range(100):
                if not stage.polls:
                    break
                await asyncio.sleep(0.01)
            assert not stage.present()
        await runner.cleanup()

    asyncio.run(visit())


def test_a_refusal_comes_as_a_popup_and_a_crash_says_so():
    async def visit():
        town = Town()
        async with open_page(town) as client:
            await client.post("/api/do", json={"tap": "scout"}, headers=pass_for())
            events = await until_done(client, pass_for())
            assert events[0]["popup"] == words.REFUSED["no_job"]

            async def crash(*_):
                raise RuntimeError("boom")
            town.app.private_message = crash
            await client.post("/api/do", json={"say": "hi"}, headers=pass_for())
            events = await until_done(client, pass_for(), events[-1]["n"])
            assert events[1]["popup"] == words.WEB_BROKE

    asyncio.run(visit())


@pytest.mark.parametrize("body", [
    "not json", "[]", "{}", '{"tap": 5}', '{"say": ""}', '{"say": "  "}', '{"tap": "scout", "say": "both"}',
    json.dumps({"say": "x" * (server.SAY_LIMIT + 1)}), json.dumps({"tap": "x" * 65}),
    '{"tap": "scout", "id": "5"}', '{"tap": "scout", "act": "5"}', '{"tap": "scout", "act": true}'])
def test_a_strange_request_does_nothing(body):
    async def visit():
        town = Town()
        async with open_page(town) as client:
            reply = await client.post("/api/do", data=body, headers=pass_for())
            assert reply.status == 400
        assert not town.stages.stage(20).since(0)

    asyncio.run(visit())


def test_a_player_cannot_pile_up_requests_and_a_banned_one_gets_nothing():
    async def visit():
        town = Town()
        gate = asyncio.Event()

        async def slow(*_):
            await gate.wait()
        town.app.private_message = slow
        async with open_page(town) as client:
            codes = [(await client.post("/api/do", json={"say": "hi"}, headers=pass_for())).status
                     for _ in range(server.AT_ONCE + 1)]
            assert codes == [200] * server.AT_ONCE + [429]
            gate.set()
            town.store.run("UPDATE players SET banned=1")
            assert (await client.get("/api/state", headers=pass_for())).status == 403

    asyncio.run(visit())


def test_the_colour_is_saved_from_the_page():
    async def visit():
        town = Town()
        async with open_page(town) as client:
            assert (await client.post("/api/theme", json={"theme": "shab"}, headers=pass_for())).status == 200
            assert (await client.post("/api/theme", json={"theme": "neon"}, headers=pass_for())).status == 400
            state = await (await client.get("/api/state", headers=pass_for())).json()
            assert state["me"]["theme"] == "shab"

    asyncio.run(visit())


def test_running_work_is_finished_when_the_server_stops():
    async def visit():
        town = Town()
        ended = []

        async def slow(*_):
            await asyncio.sleep(0.05)
            ended.append(True)
        town.app.private_message = slow
        async with open_page(town) as client:
            await client.post("/api/do", json={"say": "hi"}, headers=pass_for())
        assert ended == [True]

    asyncio.run(visit())


def test_a_port_that_is_taken_does_not_stop_the_bot():
    async def visit():
        town = Town()
        first = await server.start(town.app, town.stages, TOKEN, "127.0.0.1", 0)
        port = first.addresses[0][1]
        assert await server.start(town.app, town.stages, TOKEN, "127.0.0.1", port) is None
        async with aiohttp.ClientSession() as session, session.get(f"http://127.0.0.1:{port}/") as page:
            assert page.status == 200
        await first.cleanup()

    asyncio.run(visit())


# ---- the card of a job, which the page draws itself

def test_the_page_draws_every_button_of_the_card_of_a_job():
    """A button of the card that the page does not know stays in the talk, and there is no way back to the card."""
    known = re.search(r"OF_CARD = /(.+?)/;", (server.STATIC / "app.js").read_text(encoding="utf-8"))[1]
    town = Town()
    town.store.neighborhood_for_chat(-5)  # so that the job can move
    player = town.player(20)
    operations.start(town.store, player["id"], 1, town.now)
    asyncio.run(town.app._show_card(20, None, operations.current(town.store, player["id"], town.now)))
    data = [button.data for row in town.telegram.sent[-1].buttons for button in row]
    assert {"scout", "places", "drop"} <= set(data) and any(d.startswith("crewlook:") for d in data)
    assert [d for d in data if not re.search(known, d)] == []


def test_the_page_offers_the_scout_of_the_crew_while_one_can_go():
    town = Town()
    player = town.player(20)
    job = operations.start(town.store, player["id"], 1, town.now)
    shown = town.picture()["job"]["crew"]
    assert shown == {"tap": f"crewlook:{job.id}:{len(job.seen)}", "text": words.crew_look_label(10)}
    town.store.run("UPDATE players SET hospital_until=?", town.now + 60)
    assert town.picture()["job"]["crew"] is None


def test_somebody_who_went_on_to_another_job_is_not_shown_the_intro_again():
    """The story stays unanswered for them, but eight frames on every visit would be in the way."""
    town = Town()
    player = town.player(20)
    assert town.picture()["intro"] is True
    scene_id = town.store.one("SELECT id FROM scenes ORDER BY id LIMIT 1")["id"]
    operations.start(town.store, player["id"], scene_id, town.now)
    seen = town.picture()
    assert (seen["intro"], seen["opening"]) == (False, True)


@pytest.mark.parametrize("path", sorted(server.STATIC.glob("*.js")), ids=lambda p: p.name)
def test_the_scripts_of_the_page_can_be_read_by_a_browser(path, tmp_path):
    """One name declared twice stops the whole page, and no other test runs the page."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    module = tmp_path / "script.mjs"
    module.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    done = subprocess.run([node, "--check", str(module)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_the_intro_offers_the_choices_of_the_game_in_the_same_words():
    """Its fifth frame also cuts the answer of the game at these words, to leave out what was seen."""
    script = (server.STATIC / "intro.js").read_text(encoding="utf-8")
    for way, label in words.OPENING_BUTTONS:
        assert f"{way}: '{label}'" in script
