"""Does the model read a written plan of the day as fairly as the buttons do?

    python3 scripts/try_daily.py

Five puzzles, each with a lazy and a careful plan: ten requests, two at a time, and more when the
service gives no answer. The careful plan names a thing for each obstacle, so it should solve at
least three of the four, and the lazy one none or one. The stories are for a person to read.
"""

import asyncio

from trial import referee, together, used

from hergomesh.game import daily, world
from hergomesh.store import Store

# (number of the puzzle, a lazy plan, a careful plan)
PLANS = (
    (1, "زرافه رو می‌برم خونه و قایمش می‌کنم",
     "ملافه‌ی گل‌دار رو می‌ندازم رو گردنش که شکل بند رخت بشه، یونجه‌ی تازه می‌ریزم جلوش که شکمش صدا نده، خاله‌ی "
     "پرحرف رو می‌فرستم دم در مأمور رو به حرف بگیره و با زبون‌بازی دل مامان‌بزرگ رو نرم می‌کنم"),
    (3, "یه آش خوب می‌برم و اول می‌شم",
     "ننه‌ی همسایه آش رو می‌پزه، لباس آشپزی می‌پوشم که شبیه آشپزها بشم، با بادبزن بوی آش رو می‌فرستم ته سالن و "
     "وقتی داور راز آش رو پرسید با زبون‌بازی جوابش رو می‌دم"),
    (4, "یواشکی می‌رم تو و می‌شینم سر کارم",
     "با نردبون تاشو از پنجره می‌رم تو که رئیس دم در نبینتم، همکار پایه‌م کارتم رو از صبح زده، لیوان چایی نصفه رو "
     "می‌ذارم رو میزم که انگار همین‌جا بودم و با بازیگری تو چشم رئیس می‌گم از هفت صبح تو بایگانی بودم"),
    (5, "گربه رو صدا می‌کنم بیاد پایین",
     "نردبون تاشو رو می‌ذارم کنار چنار، با بلندگوی دستی سگه رو می‌ترسونم که بره، در قوطی تن ماهی رو باز می‌کنم که "
     "گربه بهم اعتماد کنه و با دستکش باغبونی بغلش می‌کنم که پنجولم نزنه"),
    (8, "بهش می‌گم یخ من از همه بهتره، بخر",
     "یخ رو می‌ذارم تو یخدون که آب نشه، با کت‌وشلوار گرون می‌رم سراغش که آدم حسابم کنه، با زبون‌بازی می‌گم یخ من "
     "یخ شهریه و قصه داره و بازیگر بیکار رو می‌ذارم کنارم که ادای یه مشتری عجول رو دربیاره"),
)


async def one(model, number, plan):
    store = Store(":memory:")
    world.seed(store)
    me = store.create_player(1, "روباه ۴۲", 0)["id"]
    now = (daily.FIRST_DAY + number - 1) * daily.DAY + 60.0
    return await daily.write(store, model, me, plan, lambda: now)


async def main():
    model = referee()
    ends = await together(one(model, number, plan) for number, *plans in PLANS for plan in plans)
    fair = unanswered = 0
    for (number, *plans), lazy, careful in zip(PLANS, ends[::2], ends[1::2]):
        print(f"\n== {number}. {daily.case(daily.FIRST_DAY + number - 1).title}")
        for name, plan, end in zip(("lazy", "careful"), plans, (lazy, careful)):
            print(f"{name}: {end.marks or end.status}\n    {plan}\n    -> {end.story}")
        if "no_model" in (lazy.status, careful.status):
            unanswered += 1
        else:
            fair += lazy.marks.count("g") <= 1 and careful.marks.count("g") >= 3
    used(model)
    print(f"{fair}/{len(PLANS) - unanswered} puzzles read fairly, {unanswered} without an answer")


if __name__ == "__main__":
    asyncio.run(main())
