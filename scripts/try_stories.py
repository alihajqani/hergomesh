"""Which version tells better stories? Ten plans, two versions, and a reader who does not know
which is which.

    python3 scripts/try_stories.py --write new.json                  # the stories of this checkout
    python3 scripts/try_stories.py --write new.json --answers answers.json   # what try_operations.py kept
    python3 scripts/try_stories.py --write old.json --root ../..     # the same plans in another one
    python3 scripts/try_stories.py --pair old.json new.json --sheet pairs.md --key key.json

Each version costs ten requests to the model, or none with kept answers. The sheet shows both stories of each plan in random
order; the key says afterwards which was which. Run it from a folder with a `.env`.
"""

import argparse
import asyncio
import json
import random
import statistics
import sys
import time
from pathlib import Path


class Winner:
    """Two sixes, which always win: the winning story is a win for a plan with holes too."""

    def randrange(self, *args):
        return 5 if args == (6,) else 0


class Loser:
    """Dice that show 1 and 2, and no jail."""

    def __init__(self):
        self.shown = 0

    def randrange(self, *args):
        self.shown += 1
        return (self.shown + 1) % 2 if args == (6,) else 99


class Keeps:
    """Asks the model once and then gives the same answer again, for the other end of the story."""

    def __init__(self, model, answer=None):
        self.model, self.answer = model, answer

    async def ask(self, *args, **options):
        if self.answer is None:
            self.answer = await self.model.ask(*args, **options)
        return self.answer


def kept(path) -> dict:
    """Answers by plan, as the parser gave them: JSON turned the obstacle numbers into text."""
    answers = json.loads(path.read_text(encoding="utf-8")) if path else {}
    for data, _ in answers.values():
        if data.get("tale"):
            data["tale"]["lines"] = {int(n): line for n, line in data["tale"]["lines"].items()}
    return answers


async def write(path, root, answers):
    sys.path[:0] = [str(root), str(root / "scripts")]
    from trial import referee, together, used
    from try_operations import FINALS, NOW, prepared

    from hergomesh.game import freetext
    model = referee()

    async def one(number, title, things, plan):
        keeps, started, ends = Keeps(model, answers.get(plan)), time.monotonic(), []
        for dice in (Winner(), Loser()):
            store, me, _ = prepared(title, things)
            reply = await freetext.final(store, keeps, me, plan, lambda: NOW, dice)
            if not reply.result:
                return None
            ends.append(reply.result.story)
            seconds = time.monotonic() - started if len(ends) == 1 else seconds
        return {"title": title, "plan": plan, "win": ends[0], "lose": ends[1], "seconds": round(seconds, 1)}

    # careful plans for the even scenes, middling ones for the others
    plans = [(n, title, things, three[2 if n % 2 == 0 else 1]) for n, (title, things, *three) in enumerate(FINALS)]
    stories = await together(one(*plan) for plan in plans)
    path.write_text(json.dumps(stories, ensure_ascii=False, indent=1), encoding="utf-8")
    told = [story for story in stories if story]
    used(model)
    print(f"{len(told)} of {len(stories)} stories in {path}, median "
          f"{statistics.median(s['seconds'] for s in told) if told else 0:.0f}s with the waiting")


def pair(first, second, sheet, key):
    versions = {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in (first, second)}
    lines, answers = ["# کدوم بهتر تعریف کرده؟", "", "برای هر شماره فقط بنویس الف، ب، یا مساوی."], {}
    number = 0
    for stories in zip(*versions.values()):
        if not all(stories):
            continue
        number += 1
        order = list(zip(versions, stories))
        random.SystemRandom().shuffle(order)
        answers[number] = {"الف": order[0][0], "ب": order[1][0]}
        lines += ["", f"## {number}. {stories[0]['title']}", "", f"نقشه: {stories[0]['plan']}"]
        for letter, (_, story) in zip("الف ب".split(), order):
            lines += ["", f"**{letter}**", "", f"- اگه بگیره: {story['win']}", f"- اگه نگیره: {story['lose']}"]
    sheet.write_text("\n".join(lines) + "\n", encoding="utf-8")
    key.write_text(json.dumps(answers, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{number} pairs in {sheet}; which is which stands in {key}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", type=Path)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--answers", type=Path)
    parser.add_argument("--pair", type=Path, nargs=2)
    parser.add_argument("--sheet", type=Path, default=Path("pairs.md"))
    parser.add_argument("--key", type=Path, default=Path("key.json"))
    options = parser.parse_args()
    if options.write:
        asyncio.run(write(options.write, options.root.resolve(), kept(options.answers)))
    elif options.pair:
        pair(*options.pair, options.sheet, options.key)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
