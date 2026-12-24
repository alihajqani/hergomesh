"""Does the model find every move in one text, and does a loss open a sensible door?

    python3 scripts/try_moves.py [--answers answers.json]

Three texts and three messages after a loss: six requests with the answers that
`try_operations.py --keep` wrote, and nine without them. The moves are checked. The messages are
for a person to read: does the secret follow from the story, and could a plan use it?
"""

import argparse
import asyncio
import sys
from pathlib import Path

from trial import referee, together, used
from try_operations import FINALS, NOW, Fair, prepared
from try_stories import Keeps, Loser, kept

from hergomesh.bot import texts
from hergomesh.game import freetext
from hergomesh.game.errors import Refused

BREAKOUT = "فراری دادن عموکریم از بازداشتگاه"
MOVES = (
    (BREAKOUT, "ممد سگ دست رو می‌برم برای قفل، یه موتور هم مفتی جور می‌کنم و سروان رو می‌پام ببینم کی می‌خوابه",
     ["buy", "get", "scout"]),
    (FINALS[0][0], "چند روز می‌رم باشگاه که زورم زیاد بشه، بعدش هم یه اسپری رنگ می‌خرم", ["train", "buy"]),
    (BREAKOUT, "یه قفل‌ساز استخدام می‌کنم که قفل بازداشتگاه رو باز کنه", ["buy"]),
)
LOST = (1, 3, 9)  # scenes whose lazy plan is lost and told on


async def read(model, scene, text, wanted):
    store, me, _ = prepared(scene)
    try:
        reply = await freetext.step(store, model, me, text, lambda: NOW, Fair())
    except Refused as refused:
        return False, f"{text}\n  refused: {refused.code}"
    moves = reply.moves or []
    got = [move["move"] for move in moves] or [reply.move]
    shown = "\n".join(f"  - {m['move']}: {m['alias'] or (m['thing'] or {}).get('name') or m.get('about')}" for m in moves)
    return got == wanted, f"{text}\n  {reply.status} {got} (wanted: {wanted})\n{shown}"


async def knock(model, number, answers):
    title, things, plan, *_ = FINALS[number]
    store, me, _ = prepared(title, things)
    reply = await freetext.final(store, Keeps(model, answers.get(plan)), me, plan, lambda: NOW, Loser())
    if not reply.result:
        return False, f"{title}: {reply.status}"
    door = await freetext.door(store, model, me, reply.result, plan, lambda: NOW)
    return bool(door), f"{title}\n{reply.result.story}\n{texts.door(door) if door else 'no door'}"


async def main(answers):
    model = referee()
    done = await together([*(read(model, *text) for text in MOVES), *(knock(model, n, answers) for n in LOST)])
    print("\n\n".join(f"{'ok ' if well else 'NOT'} {shown}" for well, shown in done))
    used(model)
    print(f"moves right: {sum(well for well, _ in done[:len(MOVES)])}/{len(MOVES)},"
          f" doors: {sum(well for well, _ in done[len(MOVES):])}/{len(LOST)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--answers", type=Path)
    path = parser.parse_args().answers
    if path and not path.exists():
        sys.exit(f"{path} is missing. Nothing was sent.")
    asyncio.run(main(kept(path)))
