"""Send steps to the real model and see which of them it reads as a whole plan.

    python3 scripts/try_early.py                    # five texts, five requests
    python3 scripts/try_early.py "متن" "متن دیگه"    # your own texts

The job is the bank of the city. Only the first and the last two texts should be "early".
"""

import asyncio
import sys

from trial import referee, together, used
from try_operations import FINALS, NOW, Fair, prepared
from hergomesh.game import freetext

TEXTS = (
    "ساعت دو که پست نگهبان عوض می‌شه می‌رم تو، کلید رو از جیب رئیس برمی‌دارم و با موتور در می‌رم",
    "چند روز جلوی بانک می‌شینم ببینم نگهبان‌ها کی عوض می‌شن",
    "به نظرت این کیسه‌های سنگین رو با چی ببرم؟",
    "می‌رم تو و پول‌ها رو برمی‌دارم",
    "شب با لباس نگهبان می‌رم تو، دوربین رو کور می‌کنم و کیسه‌ها رو می‌برم",
)


async def read(model, text):
    store, me, _ = prepared(FINALS[0][0])
    reply = await freetext.step(store, model, me, text, lambda: NOW, Fair())
    return f"{reply.status}{f' ({reply.move})' if reply.move else ''}: {text}" + (
        f"\n   {reply.text}" if reply.status == "chat" else "")


async def run(model, texts):
    print("\n".join(await together([read(model, text) for text in texts])))


if __name__ == "__main__":
    model = referee()
    asyncio.run(run(model, sys.argv[1:] or TEXTS))
    used(model)
