"""The way to Telegram from a server that cannot reach it: a Cloudflare Worker that only this bot may use."""

import asyncio
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramRetryAfter
from aiohttp import web

from hergomesh.bot import telegram
from hergomesh.bot.messages import Button, Post
from hergomesh.config import load_config

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "deploy" / "telegram-gateway.js"
RUN = """
const asked = [];
globalThis.fetch = async (url, init) => {
  if (process.argv[3] === "down") throw new Error("connect failed: " + url);
  asked.push({ url, method: init.method, cache: init.cache, redirect: init.redirect,
               headers: [...new Headers(init.headers)], body: await new Response(init.body).text() });
  return new Response('{"ok":true}', { status: 200, headers: { "content-type": "application/json" } });
};
const worker = (await import(process.argv[1])).default;
const [request, env] = JSON.parse(process.argv[2]);
const { url, ...init } = request;
const reply = await worker.fetch(new Request(url, init), env);
console.log(JSON.stringify({ status: reply.status, text: await reply.text(), headers: [...reply.headers], asked }));
"""


def through(path, method="POST", secret="S", known="S", state="up"):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    request = {"url": "https://gate.example" + path, "method": method,
               "headers": {"content-type": "x/y", "cf-connecting-ip": "1.2.3.4",
                           **({"x-gateway-secret": secret} if secret else {})},
               **({"body": "سلام"} if method == "POST" else {})}
    done = subprocess.run(["node", "--input-type=module", "-e", RUN, WORKER.as_uri(),
                           json.dumps([request, {"GATEWAY_SECRET": known} if known else {}]), state],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# ---- the Worker

def test_a_call_goes_on_to_telegram_without_the_secret():
    out = through("/bot1:T-_/sendMessage")
    asked = out["asked"][0]
    assert (out["status"], out["text"]) == (200, '{"ok":true}') and dict(out["headers"])["cache-control"] == "no-store"
    assert (asked["url"], asked["body"]) == ("https://api.telegram.org/bot1:T-_/sendMessage", "سلام")
    assert dict(asked["headers"]) == {"content-type": "x/y"}  # not the secret, not the address of the server
    assert (asked["cache"], asked["redirect"]) == ("no-store", "manual")


@pytest.mark.parametrize("path, method, secret, known, status", [
    ("/bot1:T/sendMessage", "POST", None, "S", 401),
    ("/bot1:T/sendMessage", "POST", "wrong", "S", 401),
    ("/bot1:T/sendMessage", "POST", "undefined", None, 401),  # the secret was never set
    ("/bot1:T/sendMessage", "GET", "S", "S", 404),
    ("/bot1:T/sendDocument", "POST", "S", "S", 404),
    ("/bot1:T/deleteWebhook", "POST", "S", "S", 404),
    ("/file/bot1:T/a.jpg", "GET", "S", "S", 404),
    ("/bot1:T/../../x/sendMessage", "POST", "S", "S", 404),
    ("/", "GET", "S", "S", 404)])
def test_nothing_else_passes(path, method, secret, known, status):
    out = through(path, method, secret, known)
    assert (out["status"], out["asked"]) == (status, [])


def test_when_telegram_is_down_the_answer_looks_like_telegram_and_hides_the_token():
    out = through("/bot1:TOKEN/sendMessage", state="down")
    assert out["status"] == 502 and "TOKEN" not in out["text"]
    assert json.loads(out["text"])["error_code"] == 502


def test_every_call_of_this_bot_is_allowed():
    """A new kind of request has to be added to the Worker too, or it fails only on the server."""
    source = "".join(path.read_text(encoding="utf-8") for path in (ROOT / "hergomesh").rglob("*.py"))
    used = {"".join([first, *map(str.title, rest)]) for first, *rest in
            (name.split("_") for name in re.findall(r"\bbot\.((?:send|edit|get|set|answer|delete|pin|leave)_\w+)", source))}
    used |= {"getUpdates", "answerCallbackQuery", "answerInlineQuery"}  # from aiogram, and `query.answer`
    allowed = set(re.findall(r'"(\w+)"', WORKER.read_text(encoding="utf-8").split("new Set([")[1].split("])")[0]))
    assert len(used) > 8 and used == allowed


# ---- the bot

class Gate:
    """A stand-in for the Worker on this computer."""

    def __init__(self, answer):
        self.answer, self.seen, self.ports = answer, [], set()

    async def __aenter__(self):
        async def take(request):
            self.ports.add(request.transport.get_extra_info("peername")[1])
            self.seen.append((request.path, request.headers, await request.post()))
            return web.Response(**self.answer)

        server = web.Application()
        server.router.add_route("*", "/{path:.*}", take)
        self.runner = web.AppRunner(server)
        await self.runner.setup()
        site = web.TCPSite(self.runner, "127.0.0.1", 0)
        await site.start()
        self.bot = Bot("42:TOKEN", session=telegram.Gateway(
            f"http://127.0.0.1:{self.runner.addresses[0][1]}", "SECRET"))
        return self

    async def __aexit__(self, *_):
        await self.bot.session.close()
        await self.runner.cleanup()


SENT = {"text": '{"ok":true,"result":{"message_id":7,"date":1,"chat":{"id":5,"type":"private"}}}',
        "content_type": "application/json"}


def test_a_message_goes_through_the_gateway_small_and_on_its_own_connection():
    text = "سلام خوبی؟ " * 370  # near the limit of Telegram

    async def play():
        async with Gate(SENT) as gate:
            for _ in range(3):
                sent = await gate.bot.send_message(5, text, reply_markup=telegram.markup(
                    [(Button("یه کار دیگه", "jobs"),)]))
            return sent, gate

    sent, gate = asyncio.run(play())
    path, headers, form = gate.seen[0]
    assert sent.message_id == 7 and path == "/bot42:TOKEN/sendMessage" and headers["x-gateway-secret"] == "SECRET"
    assert form["text"] == text and json.loads(form["reply_markup"])["inline_keyboard"][0][0]["text"] == "یه کار دیگه"
    assert int(headers["content-length"]) < 1.2 * len(text.encode())  # a server in Iran loses connections that send much
    assert len(gate.ports) == 3


def test_a_picture_goes_through_the_gateway_as_its_id():
    """The server cannot send files. Telegram knows the picture already, so its id is enough."""
    text, photo = "کُری سر ۲ آبرو " * 60, "AgAC" + "x" * 80

    async def play():
        async with Gate(SENT) as gate:
            out = telegram.Outbox(gate.bot)
            return await out(Post(-5, None, text, picture=photo)), await out(Post(-5, 7, text, picture=photo)), gate.seen

    sent, edited, [new, edit] = asyncio.run(play())
    assert (sent, edited) == (7, 7) and new[2]["photo"] == photo and new[2]["caption"] == text
    media = json.loads(edit[2]["media"])
    assert edit[0] == "/bot42:TOKEN/editMessageMedia" and (media["media"], media["caption"]) == (photo, text)
    assert all(int(headers["content-length"]) < 5000 for _, headers, _ in (new, edit))


@pytest.mark.parametrize("answer", [
    {"text": "Unauthorized", "status": 401},
    {"text": "<html>error code: 1027 https://x/bot42:TOKEN/y</html>", "status": 429, "content_type": "text/html"},
    {"text": '{"ok":false,"error_code":502,"description":"Bad Gateway"}', "status": 502}])
def test_an_answer_that_is_not_from_telegram_counts_as_no_answer(answer):
    async def play():
        async with Gate(answer) as gate:
            with pytest.raises(telegram.NO_ANSWER) as caught:
                await gate.bot.get_me()
            return str(caught.value)

    told = asyncio.run(play())
    assert "TOKEN" not in told and (str(answer["status"]) in told or "Bad Gateway" in told)


def test_a_call_without_fields_is_an_ordinary_form():
    async def play():
        async with Gate({"text": '{"ok":true,"result":[]}'}) as gate:
            return await gate.bot.get_updates(), gate.seen[0]

    updates, (path, headers, form) = asyncio.run(play())
    assert (updates, path, len(form)) == ([], "/bot42:TOKEN/getUpdates", 0)
    assert headers["content-type"] == "application/x-www-form-urlencoded"


def test_a_refusal_of_telegram_stays_what_it_is():
    async def play():
        async with Gate({"text": '{"ok":false,"error_code":429,"description":"Too Many Requests",'
                                 '"parameters":{"retry_after":3}}', "status": 429}) as gate:
            with pytest.raises(TelegramRetryAfter):
                await gate.bot.send_message(5, "x")

    asyncio.run(play())


# ---- the settings

def test_without_the_settings_the_bot_asks_telegram_itself(tmp_path):
    config = load_config(tmp_path / "none", {"BOT_TOKEN": "42:T"})
    session = telegram.session_for(config)
    assert not isinstance(session, telegram.Gateway) and session.api.base.startswith("https://api.telegram.org")


def test_with_the_settings_it_asks_the_gateway(tmp_path):
    config = load_config(tmp_path / "none", {"TELEGRAM_API_BASE": "https://tg.example.com/", "TELEGRAM_GATEWAY_SECRET": "S"})
    session = telegram.session_for(config)
    assert session.api.api_url("42:T", "getMe") == "https://tg.example.com/bot42:T/getMe"


@pytest.mark.parametrize("base, secret", [("http://tg.example.com", "S"), ("https://tg.example.com", "")])
def test_half_a_setting_stops_the_start(tmp_path, base, secret):
    """Without https the token could be read on the way; without the secret nothing would be answered."""
    with pytest.raises(SystemExit, match="TELEGRAM_"):
        load_config(tmp_path / "none", {"TELEGRAM_API_BASE": base, "TELEGRAM_GATEWAY_SECRET": secret})
