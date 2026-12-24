"""Open the web app in a normal browser, on a city that lives only in memory.

    .venv/bin/python scripts/webapp_preview.py           # ready-made texts, no model
    .venv/bin/python scripts/webapp_preview.py --model   # the models of .env: costs real requests

Prints one address for each visitor. It uses no Telegram, no real token and never hergomesh.db.
Stop it with Ctrl+C.
"""

import argparse
import asyncio
import hashlib
import hmac
import json
import secrets
import sys
import time
from pathlib import Path
from urllib.parse import quote, urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hergomesh.bot.controller import App
from hergomesh.config import load_config
from hergomesh.game import court, places
from hergomesh.referee import Referee
from hergomesh.store import Store
from hergomesh.web import server
from hergomesh.web.stage import Stages

NEW, KNOWN = 1, 2  # the two visitors
STORIES = (
    (11, "other", 1, 300, "تو مسابقه‌ی زیرزمینی کشتی، راند سوم غلام دیزل نشست رو زمین و یه لیوان آب خواست. "
                          "داور دست برنده رو برد بالا و پارکینگ از سوت ترکید."),
    (12, "other", 0, 0, "می‌خواست شهردار بشه. رأی‌ها رو شمردن: یکی به اسم خودش، که اونم خط‌خورده بود."),
    (13, "theft", 1, 600, "تابلوی میدون رو برد و جاش یه کاغذ گذاشت: «برمی‌گردم.» هنوز برنگشته."),
    (14, "sabotage", 1, 180, "یه قاشق نمک ریخت تو شربت کبابی روبه‌رویی. تا ظهر صف اومد این‌ور خیابون."))


def ticket(tg_id, token):
    fields = {"auth_date": str(int(time.time())), "user": json.dumps({"id": tg_id})}
    lines = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    return urlencode(fields | {"hash": hmac.new(secret, lines.encode(), hashlib.sha256).hexdigest()})


def furnish(app):
    """Some neighborhoods, people and news, so that the city is not empty."""
    store, now = app.store, time.time()
    hoods = []
    for chat_id, name in ((-1, "محله‌ی کوچه‌باغ"), (-2, "محله‌ی راه‌آهن"), (-3, "محله‌ی پشت‌بوم")):
        hoods.append(store.neighborhood_for_chat(chat_id)["id"])
        store.run("UPDATE neighborhoods SET name=? WHERE id=?", name, hoods[-1])
    ids = {}
    for place, tg_id in enumerate((KNOWN, 11, 12, 13, 14, 15, 16)):
        ids[tg_id] = app._player(tg_id)[0]["id"]
        store.run("UPDATE players SET neighborhood_id=?, coins=?, protected_until=0 WHERE id=?",
                  hoods[place % 3], 260 + 170 * place, ids[tg_id])
    store.run("UPDATE players SET jail_until=? WHERE id=?", now + 1500, ids[16])
    for place, (tg_id, kind, won, coins, story) in enumerate(STORIES):
        store.run("INSERT INTO actions(player_id, kind, success, delta, story, layer, created_at)"
                  " VALUES(?,?,?,?,?,1,?)", ids[tg_id], kind, won, coins, story, now - 8000 + 1900 * place)
    wallet = store.run("INSERT INTO actions(player_id, target_id, kind, success, delta, story, layer, created_at)"
                       " VALUES(?,?,'theft',1,50,?,1,?)", ids[15], ids[13],
                       "دستش رو کرد تو جیب همسایه و گفت دنبال دمپایی خودش می‌گرده.", now - 200).lastrowid
    store.run("INSERT INTO actions(player_id, kind, success, delta, story, layer, created_at)"
              " VALUES(?,'other',1,60,?,1,?)", ids[KNOWN], "یه بستنی فروخت که آب شده بود.", now - 90000)
    court.open_lawsuit(store, ids[13], wallet, now)
    bank = store.one("SELECT id FROM scenes WHERE title='سرقت از بانک مرکزی محله'")["id"]
    here = store.player(ids[KNOWN])["neighborhood_id"]
    for obstacle, secret in ((0, "نگهبان ساعت دو عوض می‌شه و پنج دقیقه کسی دم در نیست"),
                             (1, "آقای وسواسی از سوسک وحشت داره")):
        places.harden(store, bank, here, [{"obstacle": obstacle, "text": secret}], now - 3000)


async def main(options):
    token = secrets.token_urlsafe(16)

    async def telegram(message):
        print("to Telegram:", type(message).__name__, getattr(message, "text", "")[:80].replace("\n", " "))
        return 1

    stages = Stages(telegram)
    store = Store(":memory:")
    providers = load_config().providers if options.model else []
    app = App(store, Referee(providers), stages, "hergomesh_preview_bot")
    furnish(app)
    page = await server.start(app, stages, token, "127.0.0.1", options.port)
    if not page:
        sys.exit(f"port {options.port} is taken: give another one with --port")
    for name, tg_id in (("a known player", KNOWN), ("a new player", NEW)):
        print(f"{name}: http://127.0.0.1:{options.port}/#tgWebAppData={quote(ticket(tg_id, token), safe='')}", flush=True)
    try:
        while True:
            await asyncio.sleep(3)
            await app.tick()
    finally:
        await page.cleanup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8090)
    parser.add_argument("--model", action="store_true", help="use the models of .env (real requests)")
    try:
        asyncio.run(main(parser.parse_args()))
    except KeyboardInterrupt:
        pass
