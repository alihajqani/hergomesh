"""Play ready scenes with a careful and a lazy plan on the real model, to read them.

    python3 scripts/try_scenes.py            # the five scenes of the trial, ten requests
    python3 scripts/try_scenes.py مجسمه       # only the titles that hold this word

The player knows every secret and has the things named below.
"""

import asyncio
import sys

from trial import referee, together, used
from try_operations import NOW, Fair, prepared, solved
from hergomesh.game import freetext

# (scene, what the player has, a lazy plan, a careful plan)
PLANS = (
    ("دزدیدن مرغ همسایه", ("کیسه‌ی دونه", "دوچرخه"),
     "می‌رم مرغ رو برمی‌دارم و میام",
     "ساعت چهار که ننه‌قلی رادیو رو تا ته زیاد کرده می‌رم تو حیاط، از کیسه‌ی دونه یه مشت می‌پاشم که مرغه "
     "سرش گرم بشه، بغلش می‌کنم و با دوچرخه در می‌رم"),
    ("برداشتن میوه‌های دم‌دست بقالی", ("گاری دستی",),
     "یه جعبه سیب برمی‌دارم و می‌دوم",
     "ساعت ده که اصغر ترازو می‌ره پشت انبار چایی بخوره، جعبه‌ی سیب رو می‌ذارم رو گاری دستی و از کوچه "
     "پشتی هل می‌دم و می‌رم"),
    ("دزدیدن مجسمه‌ی میدون و جا زدن خودت به‌جاش", ("وانت", "اسپری رنگ", "لباس نگهبان"),
     "مجسمه رو برمی‌دارم و خودم می‌شینم جاش",
     "یه عالمه کبوتر دور میدون جمع می‌کنم که شهردار خط‌کش برگرده، مجسمه رو می‌ذارم پشت وانت، خودم رو با "
     "اسپری رنگ برنزی می‌کنم و خشک وایمیسم که مردم از پشت طناب جشن فکر کنن مجسمه‌ام"),
    ("راه انداختن باند و سردسته شدن", ("سرمایه‌ی اولیه", "خبرنگار فضول"),
     "می‌رم وسط محل داد می‌زنم من سردسته‌ام",
     "با سرمایه‌م اون دو تا لات رو که از قلی گنده دلخورن می‌کشم طرف خودم، خبرنگار فضول رو می‌فرستم خبرچین "
     "رو سرگرم کنه، بعد جلوی همه اسم ننه‌ی قلی گنده رو میارم که نرم بشه و خودم رو سردسته اعلام می‌کنم"),
    ("جا زدن یه کاسه‌ی تقلبی به‌جای عتیقه به توریست", ("چایی و خاک", "بازیگر بیکار"),
     "کاسه رو می‌دم به توریسته و می‌گم عتیقه‌ست",
     "کاسه رو تو چایی و خاک می‌خوابونم که صدساله بشه، کنار بساطم عود روشن می‌کنم که خانم گل‌اندام اعتماد "
     "کنه و بازیگر بیکار رو مشتری رقیب جا می‌زنم که دست‌دست نکنه"),
)


async def play(model, title, things, plan):
    store, me, job = prepared(title, things)
    reply = await freetext.final(store, model, me, plan, lambda: NOW, Fair())
    return reply, len(job.card["obstacles"])


async def run(model, word):
    wanted = [row for row in PLANS if word in row[0]]
    answers = await together([play(model, title, things, plan)
                              for title, things, *plans in wanted for plan in plans])
    for i, (title, _, *plans) in enumerate(wanted):
        print(f"\n## {title}")
        for name, plan, (reply, count) in zip(("lazy", "careful"), plans, answers[2 * i:2 * i + 2]):
            result = reply.result
            if not result or result.layer == 3:
                print(f"{name}: no answer ({reply.status})")
                continue
            marks = "، ".join(f"{mark.name}={mark.state}" for mark in result.marks)
            print(f"{name}: {solved(result)} of {count}, chance {result.chance}% | {marks}\n   {result.story}")


if __name__ == "__main__":
    model = referee()
    asyncio.run(run(model, sys.argv[1] if len(sys.argv) > 1 else ""))
    used(model)
