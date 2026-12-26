"""The small web server of the page. It runs inside the bot, so the page and the chat share one
game, one database connection and one set of locks."""

import asyncio
import json
import logging
import re
import secrets
from collections import deque
from pathlib import Path

from aiohttp import web

from hergomesh.bot import texts
from hergomesh.journal import VIA
from hergomesh.web import looks, signin
from hergomesh.web.state import picture

log = logging.getLogger(__name__)

# What the page may say that it showed. A fixed list, so that a page cannot write its own words into the journal.
SEEN = re.compile(r"open|back|hide|group|link|tab:(city|hoods|play|folk|me)|place:(cafe|hood|gym|bazaar|jail|clinic)"
                  r"|theme:(kashi|anar|shab|zaferan|banafsh)|intro:([1-8]|skip:[1-3]|way:(run|mine|write)|done)")
SEEN_PER_MINUTE = 60  # of one player
SHARED_FOR = 900  # seconds that a file for Telegram to fetch stays there

STATIC = Path(__file__).with_name("static")
SAY_LIMIT = 2000  # characters
TAP_LIMIT = 64  # bytes of a button, as in Telegram
AT_ONCE = 3  # things that one player can have running
POLL_SECONDS = 25
FINISH = 30  # seconds that running plans get when the bot stops
HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline';"
        " font-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none';"
        " frame-ancestors https://web.telegram.org https://*.telegram.org"),
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".ttf": "font/ttf"}


def _file(path):
    async def send(request):
        cache = "public, max-age=2592000" if path.suffix == ".ttf" else "no-cache"
        return web.FileResponse(path, headers={
            "Content-Type": TYPES[path.suffix] + ("" if path.suffix == ".ttf" else "; charset=utf-8"),
            "Cache-Control": cache})
    return send


@web.middleware
async def _safe(request, handler):
    try:
        reply = await handler(request)
    except web.HTTPException as error:
        error.headers.update(HEADERS)
        raise
    reply.headers.update(HEADERS)
    return reply


def _bad(reason):
    return web.HTTPBadRequest(text=reason)


async def _body(request) -> dict:
    try:
        body = json.loads(await request.text())
    except ValueError:
        raise _bad("not json") from None
    if not isinstance(body, dict):
        raise _bad("not an object")
    return body


def _wish(body) -> tuple:
    """What the player does: ("tap", data, message id, act) or ("say", text, None, act). The page
    chooses the number `act`, and gets it back in everything that comes out of it."""
    tap, say, message_id, act = (body.get(key) for key in ("tap", "say", "id", "act"))
    if any(number is not None and (type(number) is not int or not 0 < number < 2**53)
           for number in (message_id, act)):
        raise _bad("bad number")
    if (tap is None) == (say is None):
        raise _bad("one of tap and say")
    if tap is not None:
        if not isinstance(tap, str) or not 0 < len(tap.encode()) <= TAP_LIMIT:
            raise _bad("bad tap")
        return "tap", tap, message_id, act
    if not isinstance(say, str) or not say.strip() or len(say) > SAY_LIMIT:
        raise _bad("bad text")
    return "say", say.strip(), None, act


def application(app, stages, token) -> web.Application:
    """The routes. `app` is the game's App and `stages` is what it sends its messages to."""
    running = set()
    seen_at = {}  # player -> when the page last said what it showed
    app.at = stages.follow
    shared = {}  # key -> (name, data, until when)

    def share(name, data) -> str:
        """Offer a file under an address that nobody can guess, and give its path."""
        for key in [key for key, (_, _, until) in shared.items() if until <= app.clock()]:
            del shared[key]
        key = secrets.token_urlsafe(32)
        shared[key] = name, data, app.clock() + SHARED_FOR
        return f"/shared/{key}/{name}"

    app.share = share

    async def fetch(request):
        name, data, until = shared.get(request.match_info["key"], (None, b"", 0))
        if name != request.match_info["name"] or until <= app.clock():
            raise web.HTTPNotFound(text="not found")
        return web.Response(body=data, content_type="application/pdf", headers={"Cache-Control": "no-store"})

    def guest(request):
        kind, _, data = request.headers.get("Authorization", "").partition(" ")
        tg_id = signin.check(data, token, app.clock()) if kind == "tma" else None
        if tg_id is None:
            raise web.HTTPUnauthorized(text="open the page from Telegram")
        player, _ = app._player(tg_id)
        if player["banned"]:
            raise web.HTTPForbidden(text="banned")
        return tg_id, player

    async def play(tg_id, kind, value, message_id, act):
        VIA.set("page")  # this task, and what it starts, is the page's
        with stages.on(tg_id, act=act) as stage:
            try:
                if kind == "say":
                    stage.add(me=value)
                    await app.private_message(tg_id, value)
                    return
                popup = await app.callback(tg_id, tg_id, value, message_id)
                if popup.text:
                    stage.add(popup=popup.text)
                if popup.after:
                    await popup.after
            except Exception:
                log.exception("a request from the page failed")
                stage.add(popup=texts.WEB_BROKE)
            finally:
                stage.add(done=True)

    async def do(request):
        tg_id, _ = guest(request)
        wish = _wish(await _body(request))
        if len(stages.stage(tg_id).acts) >= AT_ONCE:
            raise web.HTTPTooManyRequests(text="wait")
        task = asyncio.create_task(play(tg_id, *wish))
        running.add(task)
        task.add_done_callback(running.discard)
        await asyncio.sleep(0)  # it starts before the next request is counted
        return web.json_response({"ok": True})

    async def seen(request):
        tg_id, _ = guest(request)
        what = (await _body(request)).get("what")
        if not isinstance(what, str) or not SEEN.fullmatch(what):
            raise _bad("unknown")
        now, times = app.clock(), seen_at.setdefault(tg_id, deque())
        while times and times[0] <= now - 60:
            times.popleft()
        if len(times) >= SEEN_PER_MINUTE:
            raise web.HTTPTooManyRequests(text="wait")
        times.append(now)
        VIA.set("page")
        app.page_seen(tg_id, what)
        return web.json_response({"ok": True})

    async def events(request):
        tg_id, _ = guest(request)
        after = request.query.get("after", "0")
        if not after.isascii() or not after.isdecimal() or len(after) > 15:
            raise _bad("bad number")
        stage = stages.stage(tg_id)
        fresh = await stage.wait(int(after), POLL_SECONDS)
        return web.json_response({"events": fresh, "last": stage.n})

    async def state(request):
        tg_id, player = guest(request)
        stage = stages.stage(tg_id)
        stage.touch()
        return web.json_response(picture(app, player) | {"last": stage.n, "busy": [act for act in stage.acts if act]})

    async def theme(request):
        _, player = guest(request)
        try:
            looks.choose(app.store, player["id"], (await _body(request)).get("theme"))
        except ValueError:
            raise _bad("unknown theme") from None
        return web.json_response({"ok": True})

    async def stop(_):
        stages.close()
        if running:
            await asyncio.wait(running, timeout=FINISH)

    server = web.Application(middlewares=[_safe], client_max_size=16 * 1024)
    server.on_shutdown.append(stop)
    server.router.add_get("/", _file(STATIC / "index.html"))
    for path in STATIC.rglob("*"):
        if path.suffix in TYPES:
            server.router.add_get(f"/{path.relative_to(STATIC).as_posix()}", _file(path))
    server.router.add_get("/shared/{key}/{name}", fetch)
    server.router.add_post("/api/do", do)
    server.router.add_post("/api/seen", seen)
    server.router.add_get("/api/events", events)
    server.router.add_get("/api/state", state)
    server.router.add_post("/api/theme", theme)
    return server


async def start(app, stages, token, host, port) -> web.AppRunner | None:
    """Open the page. The bot goes on without it when the port is taken."""
    runner = web.AppRunner(application(app, stages, token), access_log=None, shutdown_timeout=2,
                           handler_cancellation=True)  # so that a closed page is noticed
    await runner.setup()
    try:
        await web.TCPSite(runner, host, port).start()
    except OSError as error:
        log.error("the web app did not start on %s:%s: %s", host, port, error)
        await runner.cleanup()
        return None
    return runner
