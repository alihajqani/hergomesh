"""Start the bot: `python -m hergomesh`."""

import asyncio
import logging
import sys
from contextlib import suppress

from hergomesh.config import load_config
from hergomesh.journal import Journal, setup_logging
from hergomesh.lock import AlreadyRunning, only_copy


def supports_python(version) -> bool:
    """Whether this runtime meets the minimum version from pyproject.toml."""
    return version >= (3, 12)


def main():
    if not supports_python(sys.version_info[:2]):
        sys.exit("Python 3.12 or newer is required; run with python3.12 -m hergomesh.")
    config = load_config()
    if not config.bot_token:
        sys.exit("BOT_TOKEN is not set: copy .env.example to .env and fill it in.")
    try:
        from hergomesh.bot import telegram
    except ModuleNotFoundError as error:
        if error.name != "aiogram":
            raise
        sys.exit("aiogram is not installed here: run with .venv/bin/python -m hergomesh")
    try:
        lock = only_copy(config.db_path)
    except AlreadyRunning as other:
        sys.exit(f"The bot is already running on {config.db_path} ({other}). Stop that copy first.")
    with lock:
        journal = Journal(config.log_dir)
        setup_logging(config.log_dir, journal)
        if not config.providers:
            logging.warning("no model is set (LLM_1_*): the city runs on ready-made texts")
        with suppress(KeyboardInterrupt):
            asyncio.run(telegram.run(config, journal=journal))


if __name__ == "__main__":
    main()
