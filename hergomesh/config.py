"""Settings from the environment and from a `.env` file."""

import os
import sys
from dataclasses import dataclass

from hergomesh.referee import Provider

PAID_DAILY_LIMIT = 1500
WEB_PORT = 8080


@dataclass
class Config:
    bot_token: str
    owner_id: int | None
    news_channel_id: int | None
    db_path: str
    llm_concurrency: int
    providers: list
    log_dir: str = "logs"
    backup_dir: str = ""  # for the daily copies of the database; empty: no copies
    web_url: str = ""  # the public https address of the web app; empty: no web app
    web_host: str = "127.0.0.1"
    web_port: int = WEB_PORT
    telegram_base: str = ""  # the https address of deploy/telegram-gateway.js; empty: Telegram itself
    telegram_secret: str = ""
    square_chat_id: int | None = None  # the group for the whole city; None: there is none
    square_link: str = ""  # the way in, which people in other chats see; empty: they do not hear of it


def read_env_file(path) -> dict:
    values = {}
    try:
        with open(path, encoding="utf-8") as file:
            lines = file.read().splitlines()
    except FileNotFoundError:
        return values
    for line in lines:
        line = line.strip().removeprefix("export ")
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if value[:1] in ('"', "'") and value.endswith(value[:1]) and len(value) > 1:
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].strip()
        values[key.strip()] = value
    return values


def _number(value):
    return int(value) if value else None


def load_config(env_path=".env", environ=os.environ) -> Config:
    """Values in the environment win over the file."""
    values = read_env_file(env_path) | dict(environ)
    base, secret = (values.get(f"TELEGRAM_{name}", "") for name in ("API_BASE", "GATEWAY_SECRET"))
    if base and not (base.startswith("https://") and secret):
        sys.exit("TELEGRAM_API_BASE must start with https:// and needs TELEGRAM_GATEWAY_SECRET.")
    link = values.get("SQUARE_LINK", "")
    if link and not link.startswith("https://t.me/"):
        sys.exit("SQUARE_LINK must start with https://t.me/.")
    providers = []
    for number in (1, 2):
        url, key, model = (values.get(f"LLM_{number}_{part}", "")
                           for part in ("URL", "KEY", "MODEL"))
        if not (url and key and model):
            continue
        limit = _number(values.get(f"LLM_{number}_DAILY_LIMIT"))
        if number == 2 and limit is None:
            limit = PAID_DAILY_LIMIT  # so that a bug cannot create a large bill
        providers.append(Provider(
            f"llm{number}", url, key, model,
            disable_thinking=values.get(f"LLM_{number}_DISABLE_THINKING", "1") != "0",
            daily_limit=limit))
    return Config(
        bot_token=values.get("BOT_TOKEN", ""),
        owner_id=_number(values.get("OWNER_ID")),
        news_channel_id=_number(values.get("NEWS_CHANNEL_ID")),
        db_path=values.get("DB_PATH") or "hergomesh.db",
        llm_concurrency=_number(values.get("LLM_CONCURRENCY")) or 3,
        providers=providers,
        log_dir=values.get("LOG_DIR") or "logs",
        backup_dir=values.get("BACKUP_DIR") or "backups",
        web_url=values.get("WEB_URL", ""),
        web_host=values.get("WEB_HOST") or "127.0.0.1",
        web_port=_number(values.get("WEB_PORT")) or WEB_PORT,
        telegram_base=base, telegram_secret=secret,
        square_chat_id=_number(values.get("SQUARE_CHAT_ID")), square_link=link)
