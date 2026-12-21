"""Time real requests of the game, one at a time, to compare services or models.

    python3 scripts/try_speed.py

It measures the first model of `.env`. Values in the environment win, so another key or model
is tried without changing the file: LLM_1_KEY=... LLM_1_MODEL=... python3 scripts/try_speed.py
Five requests: a step, a new scene, a final plan twice and an escape.
"""

import asyncio
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # to run without installing

from hergomesh.config import load_config
from hergomesh.game import freetext, operations
from hergomesh.referee import Referee
from try_operations import FINALS, NOW, Fair, city, prepared, solved

BANK, THINGS, LAZY, _, CAREFUL = FINALS[0]


def calls(model):
    """(name, a coroutine) for each request; each one has a city of its own."""
    async def step():
        store, me, _ = prepared(BANK)
        return await freetext.step(store, model(), me, "چند روز جلوی بانک می‌شینم ببینم نگهبان‌ها کی عوض می‌شن",
                                   lambda: NOW, Fair())

    async def goal():
        store, me = city()
        return await freetext.goal(store, model(), me, "می‌خوام شهربازی متروکه رو با حقه از صاحبش بگیرم",
                                   lambda: NOW, Fair())

    async def final(plan):
        store, me, _ = prepared(BANK, THINGS)
        return await freetext.final(store, model(), me, plan, lambda: NOW, Fair())

    async def escape():
        store, me, job = prepared(BANK)
        operations.go(store, me, {}, None, ("برد.", "باخت."), 1, NOW, Fair(), (6, 6))
        return await freetext.escape(store, model(), me, "می‌پیچم تو بازار شلوغ و لباسم رو عوض می‌کنم",
                                     lambda: NOW, Fair())

    return (("step", step()), ("new scene", goal()), ("lazy plan", final(LAZY)),
            ("careful plan", final(CAREFUL)), ("escape", escape()))


async def run(providers) -> None:
    times, missed = [], 0
    for name, call in calls(lambda: Referee(providers)):
        started = time.monotonic()
        reply = await call
        seconds = time.monotonic() - started
        result = reply.result
        answered = reply.status != "no_model" and not (result and result.layer == 3)
        extra = f", {solved(result)} solved" if answered and result and result.marks else ""
        print(f"{name}: {seconds:.1f}s {'ok' if answered else 'NO ANSWER'}{extra}", flush=True)
        times.append(seconds) if answered else None
        missed += not answered
    print(f"median {statistics.median(times):.1f}s, longest {max(times):.1f}s, {missed} without an answer"
          if times else "no model answered")


if __name__ == "__main__":
    first = [provider for provider in load_config().providers if provider.name == "llm1"]
    if not first:
        sys.exit("Set LLM_1_URL, LLM_1_KEY and LLM_1_MODEL first (see .env.example). Nothing was sent.")
    asyncio.run(run(first))
