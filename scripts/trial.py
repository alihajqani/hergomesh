"""What the trials of the real model share: the model, at most two requests at once, a memory city.

A trial never touches the city database.
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # to run without installing

from hergomesh.config import load_config
from hergomesh.referee import Referee
from try_operations import AT_ONCE, Patient


def referee() -> Patient:
    """The first model, asked again when it gives no answer; stops if there is none."""
    config = load_config()
    if not any(provider.name == "llm1" for provider in config.providers):
        sys.exit("Set LLM_1_URL, LLM_1_KEY and LLM_1_MODEL first (see .env.example). Nothing was sent.")
    return Patient(lambda: Referee(config.providers))


async def together(calls) -> list:
    """Run these, two at a time."""
    turns = asyncio.Semaphore(AT_ONCE)

    async def one(call):
        async with turns:
            return await call

    return await asyncio.gather(*(one(call) for call in calls))


def used(model):
    print(f"\n{model.asked} requests, {model.unanswered} without a usable answer")
