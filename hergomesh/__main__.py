"""Start the bot: `python -m hergomesh`."""

import asyncio
import logging
import sys
from contextlib import suppress

from hergomesh.config import load_config
from hergomesh.journal import Journal, setup_logging


def main():
    config = load_config()
    if not config.bot_token:
        sys.exit("BOT_TOKEN is not set: copy .env.example to .env and fill it in.")
    try:
        from hergomesh.bot import telegram
    except ModuleNotFoundError as error:
        if error.name != "aiogram":
            raise
        sys.exit("aiogram is not installed here: run with .venv/bin/python -m hergomesh")
    journal = Journal(config.log_dir)
    setup_logging(config.log_dir, journal)
    if not config.providers:
        logging.warning("no model is set (LLM_1_*): the city runs on ready-made texts")
    with suppress(KeyboardInterrupt):
        asyncio.run(telegram.run(config, journal=journal))


if __name__ == "__main__":
    main()
