"""Does the model keep the names that players give, and is its line about a purchase usable?

    python3 scripts/try_names.py        # all of them
    python3 scripts/try_names.py 4 7    # only these

Steps in one scene, on a city that lives only in memory. It prints what a player would see. Passes
when no name is lost or made up, and no such name became a new thing for the whole city.
"""

import asyncio
import sys

from trial import referee, together, used
from try_operations import NOW, Fair, prepared

from hergomesh.game import freetext
from hergomesh.game.errors import Refused
from hergomesh.game.world import key

SCENE = "فراری دادن عموکریم از بازداشتگاه"
# (what the player writes, the name that must stay; None: there is none). A named person must come
# out as a helper. The eighth is word for word what the owner wrote and the model misread.
PEOPLE = ("ممد", "اکبر", "ننه", "داداش")
TEXTS = (
    ("برای قفل بازداشتگاه ممد تیزدست رو با خودم می‌برم که ۱۰ تا سکه ازم می‌خواد", "ممد تیزدست"),
    ("به اکبر دست‌فرمون می‌گم با ماشینش سر کوچه منتظرم باشه", "اکبر دست‌فرمون"),
    ("ننه‌صغری رو اجیر می‌کنم که دم بازداشتگاه جیغ و داد راه بندازه", "ننه‌صغری"),
    ("رخش رو می‌خرم، همون موتور قراضه‌ی سر کوچه", "رخش"),
    ("یه موتور می‌خرم", None),
    ("یه قفل‌ساز استخدام می‌کنم", None),
    ("وانت پسرخاله‌م رو قرض می‌گیرم", "وانت پسرخاله‌م"),
    ("برای قفل بازداشگاه ممد سگ دست رو میبرم.", "ممد سگ دست"),
    ("داداشم هم باهام میاد", "داداشم"),
)


def same(got, wanted) -> bool:
    """A longer or shorter form of the name is fine: «ممد» for «ممد تیزدست»; spaces do not count."""
    if wanted is None or got is None:
        return got is wanted
    return key(got) in key(wanted) or key(wanted) in key(got)


async def main():
    model = referee()

    async def one(text, wanted):
        store, me, _ = prepared(SCENE)
        known = {row["id"] for row in store.all("SELECT id FROM things")}
        try:
            reply = await freetext.step(store, model, me, text, lambda: NOW, Fair())
        except Refused as refused:
            return text, wanted, f"refused: {refused.code}", None, "", "", "", True
        thing = reply.thing or {}
        offers = freetext.operations.current(store, me, NOW).offers
        kept = offers.get(str(thing["id"]), {}) if thing else {}
        row = store.one("SELECT * FROM things WHERE id=?", thing["id"]) if thing else None
        name = f"{row['type']} {row['name']}" if row else ""
        spoiled = wanted is not None and (
            not row or (row["id"] not in known and same(row["name"], wanted))
            or (wanted.startswith(PEOPLE) and row["type"] != "helper"))
        return (text, wanted, f"{reply.status} {reply.move}", kept.get("alias"), reply.text, kept.get("line", ""),
                name + ("" if not thing or thing["id"] in known else " (new in the city)"), spoiled)

    chosen = [TEXTS[int(number) - 1] for number in sys.argv[1:]] or TEXTS
    right = answered = 0
    for text, wanted, status, alias, line, after, name, spoiled in await together(one(*pair) for pair in chosen):
        answered += status.split()[0] != "no_model"
        right += status.split()[0] != "no_model" and same(alias, wanted) and not spoiled
        print(f"\n{text}\n  {status} | name: {alias} (wanted: {wanted}) | thing: {name}\n  offer: {line}\n  bought: {after}")
    used(model)
    print(f"names right: {right} of {answered} answered, {len(chosen)} asked")
    print("INCONCLUSIVE" if right == answered < len(chosen) else "PASSED" if right == len(chosen) else "NOT PASSED")


if __name__ == "__main__":
    asyncio.run(main())
