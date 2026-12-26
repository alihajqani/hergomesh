"""Everything the players read, in Persian."""

import math
from urllib.parse import quote

from hergomesh.game import daily
from hergomesh.game.body import COACH_EVERY, DAY, FORGET_AFTER, TOP_LEVEL, TRAININGS
from hergomesh.game.dares import CAUGHT, DAILY as DARE_DAILY, PASSED, SEAT, SQUARE_DAILY, START as CREW_START, WAYS
from hergomesh.game.freetext import PLAN_LIMIT
from hergomesh.game.operations import GO_COST, GRAB_CHANCE, STEP_COST, WRITTEN_BONUS, called
from hergomesh.game.opening import PAY as OPENING_PAY
from hergomesh.game.leave import WAIT as LEAVE_WAIT
from hergomesh.game.fights import ANSWER_SECONDS, COST as FIGHT_COST, MOST_COINS, PURSUIT_COST, STEP, STUDY_COST, WEAK, WRITTEN
from hergomesh.game.officer import ESCAPES
from hergomesh.game.offices import GUARD_SECONDS, PAY as OFFICE_PAY, PRICE as OFFICE_PRICE
from hergomesh.game.seeds import FIGHTS
from hergomesh.game.watch import ARMS
from hergomesh.game.whodunit import SORRY
from hergomesh.game.world import COSTS, reward, trained as only_training
from hergomesh.game.rules import (BAIL_COST, CITY_POT, DISASTER as ONE, ENERGY_MAX, ESCAPE_PENALTY,
                                  CITY_PAY, LEGEND as TWENTY, ODDS, PLAN_COST, ROB_DIFFICULTY, TARGET_SHARE, fa, chain_bonus,
                                  needed, normalize, odds)

NUMBERED_NICKNAME = "بازیکن {}"
ROLE_NAMES = {"driver": "راننده", "hacker": "هکر", "lookout": "کشیک"}
TITLES = {"traitor": "خائن معروف", "thief": "جیب‌بر محله"}
HEIST_TARGETS = ("خزانه‌ی بانک شهر", "طلافروشی راسته‌بازار", "گاوصندوق سینما",
                 "انبار شکلات‌فروشی", "صندوق شهرداری")

REFUSED = {
    "banned": "دسترسیت به شهر بسته شده.",
    "leave_tied": ("الان وسط یه ماجرایی هستی که به بقیه هم ربط داره: سرقت گروهی، دعوا، دادگاه یا پرونده. "
                   "حداکثر چند ساعت دیگه تموم می‌شه؛ بعدش دوباره بزن."),
    "jail": ("🚔 تو زندانی! صبر کن، یا به یکی بگو از «👥 آدم‌های شهر» درت بیاره. "
             "فرار، هم‌سلولی و فرستادن نوچه به جات هم تو «🪪 وضعیتم» هست."),
    "cell_used": "این بار از هم‌سلولی و ورزش استفاده‌ت رو کردی. بقیه‌ش صبره.",
    "hospital": "تو بیمارستانی. یه کم استراحت کن.",
    "no_energy": "انرژیت تموم شده. هر ۳۰ دقیقه یکی برمی‌گرده.",
    "busy": "داور هنوز داره نقشه‌ی قبلیت رو بررسی می‌کنه.",
    "empty": "نقشه‌ت خالیه.",
    "self_target": "خودت رو که نمی‌تونی هدف بگیری.",
    "unknown_target": "همچین اسمی تو شهر نداریم.",
    "target_protected": "این تازه‌وارده و فعلاً امنه.",
    "target_repeat": "امروز یه بار سراغش رفتی. بذار برای فردا.",
    "target_full": "امروز سه نفر سراغش رفتن. بذار یه نفسی بکشه.",
    "target_away": "الان سر جاش نیست که باهاش درگیر بشی. فقط خونه‌ش دم دسته.",
    "target_in_fight": "همین الان یکی دیگه یقه‌ش رو گرفته. چند دقیقه‌ی دیگه بیا.",
    "in_fight": "یه درگیری نیمه‌تموم داری. اول تکلیف همون معلوم بشه.",
    "unknown_fight": "همچین حمله‌ای نداریم.",
    "fight_late": "دیگه دیر شده؛ این ماجرا تموم شده.",
    "chase_over": "دیگه بهش نمی‌رسی. رفت.",
    "in_court": "پرونده‌ش رفته دادگاه. بذار قاضی کارش رو بکنه.",
    "got_back": "خودت گرفتیش و پولت رو پس گرفتی. دیگه شکایتی نمونده.",
    "weak_known": "ضعفش رو که می‌دونی! وقتشه ازش استفاده کنی.",
    "watch_full": "نگهبانت فقط دو تا دست داره. اول یکی رو ازش بگیر.",
    "interrupted": "وسط کار یه چیزی جور نشد و حمله نصفه موند. انرژیت برگشت.",
    "friend_out": "دیگه تو زندان نیست! این کار رو ول کن و برو سراغ یکی دیگه.",
    "too_small": "حداقل جایزه ۱۰۰ سکه‌ست.",
    "no_coins": "سکه‌ت کافی نیست.",
    "not_jailed": "تو زندان نیست.",
    "free": "تو که زندان نیستی!",
    "opening_done": "ماجرای کیف تموم شده! بقیه‌ی کارها تو «🎲 بریم خلاف»ه.",
    "escape_used": "این بار شانست رو امتحان کردی. نگهبان‌ها چهارچشمی می‌پانت.",
    "not_victim": "فقط خود قربانی می‌تونه شکایت کنه.",
    "already_today": "این آدم امروز یه بار محاکمه شده.",
    "no_group": "اول باید تو یه گروه بازی کنی تا محله داشته باشی.",
    "used": "برای این ماجرا قبلاً دادگاه تشکیل شده.",
    "not_yours": "این خبر مال تو نیست.",
    "hidden": "این خبر پنهان شده.",
    "limit": "محله الان خیلی خبر گرفته. یه دقیقه دیگه.",
    "already": "قبلاً پخشش کردی.",
    "daily_over": "نقشه‌ی امروزت تموم شده. فردا یکی تازه میاد.",
    "daily_old": "این مال یه روز دیگه‌ست. نقشه‌ی امروز رو از «🧩 نقشه‌ی روز» بردار.",
    "daily_used": "این یکی رو خرج کردی یا جایی براش نمونده.",
    "daily_open": "هنوز برای همه‌ی مانع‌ها چیزی انتخاب نکردی.",
    "daily_idle": "داور امروز به اندازه‌ی کافی متن ازت خونده. بقیه‌ش رو با دکمه‌ها بچین.",
    "daily_first": "اول نقشه‌ی امروز رو تموم کن، بعد پز بده!",
    "job_open": "یه کار نیمه‌تموم داری. اول اون رو تموم کن یا ولش کن.",
    "no_job": "الان کاری دستت نیست. از «🎲 بریم خلاف» یکی بردار.",
    "in_chase": "پلیس دنبالته! اول فرار کن.",
    "unknown_scene": "همچین کاری دیگه تو شهر نیست.",
    "won_recently": "این یکی رو همین هفته زدی و همه حواسشون جمعه. یه هفته بعد.",
    "in_raid": "نقشه‌ت در حال اجراست و صاحب اون‌جا خبردار شده. حداکثر ۱۰ دقیقه صبر کن تا تاس بیفته.",
    "guard_late": "دیگه دیر شده؛ این ماجرا تموم شده.",
    "no_office": "همچین نقشی تو شهر نداریم.",
    "office_have": "تو که یه نقش داری! هر نفر یه نقش.",
    "office_taken": "یکی زودتر از تو این نقش رو گرفته. تا آخر هفته‌ش صبر کن، یا برو سراغش!",
    "office_job": "یه نقشه‌ی باز برای همین‌جا داری. اول اون رو تموم کن یا ولش کن.",
    "own_office": "این‌جا دست خودته! از خودت که نمی‌تونی بدزدی.",
    "job_begun": "دست به کار شدی و دیگه نمی‌شه جاش رو عوض کرد. ولش کن و از اول بردار.",
    "unknown_hood": "همچین محله‌ای نداریم.",
    "nothing_left": "هرچی بود رو فهمیدی. وقتشه دست به کار بشی.",
    "old_plan": "این دکمه مال یه نقشه‌ی قدیمیه. اگه هنوز کاری دستته، «🎬 اجرای نقشه» رو بزن.",
    "unknown_thing": "همچین چیزی پیدا نمی‌شه.",
    "have_it": "این رو که داری!",
    "trained": "امروز این رو تمرین کردی. بدنت استراحت می‌خواد.",
    "top_level": "تو این یکی دیگه استادی. بالاتر از این نداریم.",
    "coached": "مربی هر سه روز یه بار وقت داره.",
    "case_closed": "این پرونده دیگه بسته شده.",
    "case_foreign": "این پرونده مال یه محله‌ی دیگه‌ست.",
    "case_self": "خودت رو که نمی‌تونی لو بدی!",
    "case_accused": "یه بار گفتی کار کی بوده. حرف مرد یکیه!",
    "case_open": "پرونده‌ی این کار هنوز بازه. بذار تموم بشه، بعد پز بده!",
    "case_not_you": "این که کار تو نبود!",
    "dare_own": "این قلک رو باید حریفت بپاد، نه خودت!",
    "dare_taken": "یکی زودتر از تو نگهبان گذاشت. تو رأی بده!",
    "dare_over": "این کُری دیگه تموم شده.",
    "dare_not_yours": "این تلافیه و مال یکی دیگه‌ست. تو رأی بده!",
    "dare_vote": "تو خودت وسط دعوایی! رأی مال تماشاچی‌هاست.",
    "dare_flag": "این دعوا مال تو نیست که پرچم سفید بزنی.",
    "square_range": "شرط از ۱ تا ۳ نوچه‌ست. مثلاً بنویس: کُری ۲",
    "square_poor": "نوچه‌هات به این شرط نمی‌رسن؛ باید دو برابرش رو داشته باشی. «کُری ۱» همیشه هست!",
    "crew_none": "نوچه‌ای نداری که بفرستی. تو کُری ببر تا بیان پیشت؛ شنبه هم دوباره دست‌کم ۱۰ تا داری.",
    "crew_gone": "این دکمه کارش رو کرده یا قدیمی شده؛ نوچه‌ی دیگه‌ای نرفت. کارت تازه‌ی کار با «🎲 بریم خلاف» میاد.",
    "crew_tired": "امروز ۳ تا کار ازشون کشیدی و دیگه نا ندارن. از ۳:۳۰ صبح دوباره می‌رن.",
    "square_one": "یه کُری باز داری. اول تکلیف اون معلوم بشه.",
    "square_full": "میدون الان شلوغه! یه دقیقه‌ی دیگه بخون.",
    "square_own": "این دکمه‌ها مال کسیه که کُری خونده.",
    "square_late": "دیر شد! حریفت نشسته و دیگه نمی‌شه لغوش کرد.",
    "square_rival": "این تلافی مال اون دو نفره. تو خودت بنویس: کُری",
    "square_closed": "🌙 میدون هر شب ۲۱:۱۵ باز می‌شه.",
    "scene_limit": "امروز سه تا کار تازه ساختی. فردا باز هم بساز، یا یکی از کارهای شهر رو بردار.",
}

RULES = """قانون‌های کوتاه:
• فقط داستان خیالی؛ نه آدم واقعی، اطلاعات شخصی یا آموزش آسیب واقعی.
• محتوای جنسی، به‌خصوص درباره‌ی کودک، توهین دینی و قومی و سیاست واقعی ممنوعه؛ تخلف جدی می‌تونه مسدودی دائم داشته باشه.
• جزئیات: /help rules"""

KEY_JOBS = "🎲 بریم خلاف"
KEY_PEOPLE = "👥 آدم‌های شهر"
KEY_ME = "🪪 وضعیتم"
KEY_TOP = "🏆 پولدارها"
KEY_MISSIONS = "🎯 کارهای امروز"
KEY_HELP = "❔ راهنمای کوتاه"
KEY_DAILY = "🧩 نقشه‌ی روز"
KEY_DARE = "🥊 کُری"
KEYS = ((KEY_JOBS, KEY_DAILY), (KEY_PEOPLE, KEY_MISSIONS), (KEY_ME, KEY_TOP, KEY_HELP))
KEYS_WITH_DARE = (*KEYS, (KEY_DARE,))  # when inline mode is on
COMMAND_OF = {KEY_JOBS: "/plan", KEY_PEOPLE: "/people", KEY_ME: "/me", KEY_TOP: "/top",
              KEY_DAILY: "/daily", "روزنامه": "/paper", "پرونده": "/case", "کار کی بود؟": "/case",
              KEY_DARE: "/dare", "کُری": "/dare", "کری": "/dare",
              KEY_MISSIONS: "/missions", KEY_HELP: "/help", "ماموریت": "/missions",
              "مأموریت": "/missions", "راهنما": "/help"}

HELP = """🎮 بازی خیلی ساده‌ست:
۱) یه کار از «بریم خلاف» بردار یا ایده‌ت رو بنویس.
۲) برای عملیات، شناسایی و آماده‌سازی کن.
۳) نقشه‌ت رو اجرا کن و جایزه بگیر.

راهنمای هر بخش رو از دکمه‌های زیر ببین؛ برای جایزه‌های امروز «کارهای امروز» رو بزن."""

HELP_SECTIONS = {
    "operation": "🎲 عملیات: از «بریم خلاف» یه کار انتخاب کن یا هدفت رو با متن آزاد بنویس. وقتی کارت کار باز شد، هر پیام قدم بعدیته؛ شناسایی، تمرین و خرید هم دکمه دارن. آخرش نقشه رو اجرا کن. آمادگی بیشتر شانس رو بالا می‌بره.",
    "people": "👥 آدم‌های شهر: بازیکن‌ها رو ببین، جایزه روی سرشون بذار یا دوست زندانی رو آزاد کن. با «⚔️ برو سراغش» دعوا، دزدی، کلک یا شوخی راه بنداز، یا بنویس «#اسم» و نقشه‌ت رو. طرف ده دقیقه وقت داره جواب بده. اگه یکی اومد سراغ خودت، با دکمه یا با نوشتن جوابش رو بده؛ نباشی، نگهبانت («🪪 وضعیتم») جواب می‌ده. تازه‌واردها موقتاً امنن.",
    "daily": "🧩 نقشه‌ی روز: هر روز یه معمای تازه، برای کل شهر یکی. چهار تا مانع داری و هفت تا وسیله، و هر وسیله فقط یه بار به کار میاد. سه بار می‌تونی امتحان کنی، با دکمه یا با نوشتن. 🟩 یعنی درسته، 🟨 یعنی نزدیکه، 🟥 یعنی نه. انرژی نمی‌خواد و ساعت سه‌ونیم شب عوض می‌شه.\n📰 روزنامه هم هر شب ساعت ۹ درمیاد.",
    "case": "🕵️ کار کی بود؟ وقتی یکی یه دزدی تمیز می‌کنه و گیر نمیفته، اسمش مخفی می‌مونه و پرونده باز می‌شه: سه تا سرنخ و چهار تا مظنون. 🔎 یعنی از یکی پرس‌وجو کن؛ یه سؤال داری و جوابش رو فقط خودت می‌بینی. 👉 یعنی کار خودشه؛ یه بار می‌تونی بگی. اگه بیشتر محله دزد رو بگن، لو می‌ره و یه تیکه از پولش می‌رسه به اونایی که درست گفتن. پس جواب‌هاتون رو بذارین رو هم، ولی حواستون باشه: دزد هم داره حرف می‌زنه!",
    "group": "🏘 گروه و محله: بات رو به گروه اضافه کن و دکمه‌ی سرقت گروهی رو بزن. برای شروع سرقت حداقل سه نفر لازمه؛ مراقب خیانت باشین!",
    "rules": RULES,
}

HELP_BUTTONS = ((('🎲 عملیات', 'help:operation'), ('👥 بازیکن‌ها', 'help:people')),
                (('🏘 گروه', 'help:group'), ('📜 قانون‌ها', 'help:rules')),
                (('🧩 نقشه‌ی روز', 'help:daily'), ('🕵️ کار کی بود؟', 'help:case')),
                 (('🔐 حریم خصوصی و حذف حساب', 'privacy'),))


def missions_board(rows):
    lines = ["🎯 کارهای امروز", "مأموریت‌ها رو انجام بده و جایزه‌ی هرکدوم رو همین‌جا بگیر؛ هر روز تازه می‌شن."]
    for mission in rows:
        icon = "✅" if mission["claimed"] else "🎁" if mission["progress"] else "▫️"
        state = "جایزه گرفته شد" if mission["claimed"] else "آماده‌ی دریافت" if mission["progress"] else "انجام‌نشده"
        lines.append(f"\n{icon} {mission['title']} — {state} · {mission['reward']} سکه")
    return "\n".join(lines)

PRIVATE_MENU = (("plan", "یه کار خلاف"), ("daily", "نقشه‌ی روز"), ("paper", "روزنامه‌ی شب"),
                ("case", "کار کی بود؟"),
                ("missions", "کارهای امروز"), ("help", "راهنمای کوتاه"),
                ("people", "آدم‌های شهر"), ("me", "وضعیتت"), ("top", "بهترین‌ها"),
                ("nick", "عوض کردن اسم"), ("bounty", "جایزه گذاشتن روی سر یکی"),
                ("bail", "درآوردن یکی از زندان"), ("privacy", "حریم خصوصی و حذف حساب"))
DARE_MENU = ("dare", "کُری با رفیق‌ها")  # joins the private menu when inline mode is on
GROUP_MENU = (("heist", "سرقت گروهی"), ("top", "بهترین‌ها"), ("plan", "نقشه کشیدن (تو پیوی)"),
              ("here", "این‌جا محله‌ی منه"), ("settings", "تنظیم رویدادها (فقط ادمین)"))

# Ready jobs, by difficulty. The button of a job holds its place in this list.
JOBS = {
    1: ("یه بسته آدامس از دکه‌ی سر کوچه کش می‌رم",
        "نون سنگک رو از دست نونوا می‌قاپم و در می‌رم",
        "دمپایی‌های جلوی استخر رو جمع می‌کنم و سر چهارراه می‌فروشم",
        "گلدون‌های پله‌ی همسایه رو به خودش می‌فروشم"),
    3: ("با لباس پیک می‌رم تو طلافروشی و با یه گردنبند میام بیرون",
        "دوچرخه‌ی رئیس پلیس رو می‌دزدم و به خودش می‌فروشم",
        "کامیون بستنی رو می‌برم ته کوچه و همه‌ش رو حراج می‌کنم",
        "خودم رو بازرس جا می‌زنم و از رستوران سر میدون پول می‌گیرم"),
    5: ("زیر بانک تونل می‌زنم و کل خزانه‌ی شهر رو خالی می‌کنم",
        "برج ساعت شهر رو شبونه می‌دزدم و جاش ماکت می‌ذارم",
        "قطار پول رو از ریل خودش می‌دزدم و تو انباری قایم می‌کنم",
        "ساختمون شهرداری رو به یه توریست می‌فروشم و غیب می‌شم"),
}
ROB_PLAN = "وسط بازار جیب {} رو می‌زنم"
LEVELS = {1: "😌 آب خوردن", 2: "🙂 آسون", 3: "😬 سخت", 4: "😰 خیلی سخت", 5: "💀 دیوونگی محض"}

# What a lost player writes. The code answers these at once, without the model.
_LOST = {"سلام", "سلام خوبی", "درود", "های", "hi", "hello", "شروع", "راهنما", "راهنمایی", "کمک", "help",
         "چیکار کنم", "چیکار باید بکنم", "چیکار باید کنم", "الان چیکار کنم", "حالا چیکار کنم", "چه کار کنم",
         "چجوری بازی کنم", "چطوری بازی کنم", "چی بنویسم", "نمیدونم", "نمیدونم چی بنویسم",
         "نمیدونم چیکار کنم"}


def is_lost(text) -> bool:
    words = "".join(c for c in normalize(text).lower() if c.isalnum() or c.isspace())  # joins half-spaces
    return " ".join(words.split()).replace("چی کار", "چیکار") in _LOST


ASK = {"plan": "بنویس چی تو سرته. هرچی باشه، مثلاً:\n"
               "می‌خوام یه تابلوی تقلبی به یه پولدار بندازم",
       "nick": "اسم تازه‌ت رو بنویس (۲ تا ۲۰ حرف)."}

BEGINNER = "🍀 ولی شانس تازه‌کار نجاتت داد!"
LEGEND = "🎲 جفت شش! افسانه‌ای!"
DISASTER = "🎲 جفت یک! گندکاری کامل. 🤦"
MISSED_BY = "فقط {} تا کم بود! 😩"

WAITING = "✅ پیامت رسید. داور داره بررسیش می‌کنه؛ ممکنه چند ده ثانیه طول بکشه. لازم نیست دوباره بفرستی."


def waiting_for(seconds):
    """A truthful wait update: elapsed time, never a made-up completion percentage."""
    elapsed = fa(seconds)
    if seconds < 30:
        return f"🔎 هنوز منتظر پاسخ داوریم؛ {elapsed} ثانیه گذشته. نتیجه همین‌جا میاد."
    if seconds < 60:
        return f"⏳ بررسی ادامه داره؛ {elapsed} ثانیه گذشته. درخواستت ثبت شده و لغو نشده."
    return f"⌛ بررسی بیشتر از معمول طول کشیده؛ {elapsed} ثانیه گذشته. هنوز منتظر جوابیم."


REJECTED = ("داور این متن رو قبول نکرد، چون با قانون‌های شهر جور نیست (/start قانون‌ها رو نشون می‌ده). "
            "انرژیش رفت؛ یه جور دیگه بنویس.")
INTERRUPTED = "وسط کار گیر افتادی و نقشه نصفه موند. انرژیت برگشت."
RESTARTED = "بات وسط کار خاموش شد و نقشه نصفه موند. انرژیت برگشت."
NO_REFEREE = "(داور در دسترس نبود)"
WEB_BROKE = "یه چیزی این وسط خراب شد. به مسئول شهر خبر دادیم؛ یه کم بعد دوباره بزن."
WEB_BUTTON = "🏙 شهر"
JAILED = "🚔 گرفتنت! ۳۰ دقیقه زندان."
HOSPITAL = "🏥 کتک خوردی! ۳۰ دقیقه بیمارستان."

PLAN_IN_PRIVATE = "نقشه‌ها رو تو پیوی بنویس تا کسی نفهمه کی هستی 🤫"
NO_PEOPLE = "هنوز کسی جز تو تو شهر نیست. دوستات رو بیار!"
NEW_PLAYER = "اسمت تو شهر: «{}». برای نقشه و خبرها، بات رو تو پیوی استارت کن."
BAD_BUTTON = "این دکمه دیگه کار نمی‌کنه."
CLOSED = "دیر رسیدی!"
JOINED = "تو تیمی! نقشت: {}"
ROLE_CHANGED = "نقشت عوض شد: {}"
CHOICE = {"loyal": "وفادار موندی 🤝 تا آخر وقت می‌تونی عوضش کنی.",
          "betray": "خیانت ثبت شد 🤫 تا آخر وقت می‌تونی عوضش کنی."}
NOT_MEMBER = "تو این سرقت نیستی."
VOTE = {"ok": "رأیت ثبت شد.", "closed": "رأی‌گیری تموم شده.",
        "not_allowed": "تو این پرونده نمی‌تونی رأی بدی.", "already": "یه بار رأی دادی."}
CITY_JOINED = "پریدی وسط! 🏃"
CITY_ALREADY = "یه بار پریدی، بسه."
SHARED = "تو محله پخش شد."
REPORTED = "گزارشت ثبت شد."
SUED = "دادگاه تو محله‌ت باز شد."
STORY_HIDDEN = "🚫 این خبر پنهان شد."
SEND_FAILED = "به محله نرسید. یه کم بعد دوباره بزن."
WORKING = "داره انجام می‌شه…"

NICK_SET = "از این به بعد اسمت «{}» ـه."
NICK_BAD = "این اسم قبول نیست: ۲ تا ۲۰ حرف، بدون لینک و @ و #."
NICK_TAKEN = "این اسم رو یکی دیگه برداشته."
BOUNTY_HELP = "این‌طوری: /bounty اسم مبلغ"
SETTINGS_HELP = "فقط ادمین: /settings on یا /settings off یا /settings دقیقه (۵ تا ۱۴۴۰)"
SETTINGS_SAVED = "تنظیم شد."
HERE_SET = "از این به بعد محله‌ت اینجاست."
HERE_WAIT = "محله رو هفته‌ای یه بار می‌شه عوض کرد."
HEIST_IS_OPEN = "یه سرقت همین الان بازه. بپر تو همون!"
HEIST_OFF = "رویدادهای این گروه خاموشه. ادمین می‌تونه با /settings on روشنش کنه."
HEIST_WAIT = "پلیس هنوز تو محله‌ست. {} دقیقه‌ی دیگه بزن."
HEIST_STARTED = "سرقت شروع شد! نقشت رو انتخاب کن."
OWNER_DONE = "انجام شد."
OWNER_UNKNOWN = "پیدا نشد."
REPORT_EMPTY = "📋 تو یک ساعت گذشته کسی بازی نکرده."


def alarm(first, more):
    """An error the owner hears about at once; the hourly report explains it."""
    text = f"🚨 یه خطا تو برنامه پیش اومد:\n{first}"
    if more:
        text += f"\n\nو {fa(more)} خطای دیگه."
    return text + "\n\nتو گزارش ساعتی به زبون ساده توضیحش می‌دم."


def _length(minutes):
    hours, rest = divmod(minutes, 60)
    parts = [f"{fa(hours)} ساعت"] if hours else []
    if rest or not hours:
        parts.append(f"{fa(rest)} دقیقه")
    return " و ".join(parts)


def outages(spans):
    """When the bot could not talk to Telegram: (start, end, minutes) of each time."""
    lines = [f"• از {start} تا {end} (حدود {_length(minutes)})" for start, end, minutes in spans]
    return ("🔌 تو این مدت به تلگرام وصل نبودم:\n" + "\n".join(lines) +
            "\n\nیا خاموش بودم یا اینترنت قطع بود. بازیکن‌ها تو این مدت جوابی نگرفتن.")


HEIST_CANCELLED = "سرقت لغو شد؛ تیم کامل نشد. انرژی‌ها برگشت."
FELL_ONE = "{} افتاد زندان."
FELL_MANY = "{} افتادن زندان."
SOLD_OUT_ONE = "🐍 تازه، یکی‌تون ما رو فروخته بود!"
SOLD_OUT_MANY = "🐍 تازه، {} نفرتون ما رو فروخته بودن!"
HEIST_OVER = "🏦 سرقت از {} تموم شد."
TRIAL_BETRAYAL = ("⚖️ دادگاه خیانت! کی ما رو فروخت؟\n"
                  "فقط اعضای همون سرقت رأی می‌دن. ۵ دقیقه وقت دارید.")
TRIAL_OVER = "⚖️ رأی‌گیری تموم شد."

BUTTON_PLAN = "✍️ نقشه دارم"
BUTTON_OWN_PLAN = "✍️ نقشه‌ی خودم"
BUTTON_AGAIN = "🎲 یه کار دیگه"
BUTTON_ESCAPE = "🏃 فرار از زندان"
BUTTON_NICK = "✏️ عوض کردن اسم"
BUTTON_HEIST = "🏦 سرقت گروهی"
BUTTON_TOP = "🏆 پولدارها"
BUTTON_HERE = "📍 محله‌ی من اینجاست"
BUTTON_ROB = "🥷 جیبش رو بزن"
BUTTON_BOUNTY = "🎯 جایزه {}"
BUTTON_BAIL = "🔓 آزادش کن ({} سکه)"
BUTTON_SHARE = "📣 پخش تو گروه محله"
BUTTON_REPORT = "🚩 گزارش این خبر"
BUTTON_REPORT_SCENE = "🚩 گزارش این کار"
BUTTON_SUE = "⚖️ شکایت"
BUTTON_LOYAL = "🤝 وفادار"
BUTTON_BETRAY = "🗡 خیانت"
BUTTON_GUILTY = "گناهکار"
BUTTON_INNOCENT = "بی‌گناه"
BUTTON_CITY = "🏃 بپر وسط"


def welcome(nickname):
    return (f"به شهر هرج‌ومرج خوش اومدی 🏙\nاسمت تو شهر: {nickname}\n\n"
            "برای شروع «بریم خلاف» رو بزن؛ یه کار انتخاب کن و نقشه‌ت رو اجرا کن.\n"
            "⚠️ فقط داستان خیالی؛ هدف واقعی یا اطلاعات شخصی ممنوع.\n"
            "راهنمای کوتاه: /help")


def arrival(nickname):
    return (f"به شهر هرج‌ومرج خوش اومدی 🏙\nاسمت تو شهر: {nickname}\n"
            "⚠️ اینجا همه‌چی داستانه؛ هدف واقعی یا اطلاعات شخصی ممنوع.\nراهنمای کوتاه: /help")


OPENING = ("🚌 داری از اتوبوس پیاده می‌شی که می‌بینی رو صندلی بغلی یه کیف جا مونده و توش یه چیزی تیک‌تاک می‌کنه.\n"
           "یه آقای کت‌وشلواری از ته خیابون داره می‌دوه سمتت.\n\n"
           "چی‌کار می‌کنی؟ یکی رو بزن، یا هر کاری تو سرته همین‌جا بنویس.")
BUTTON_INTRO = "▶️ ببین چی شد"
OPENING_BUTTONS = (("run", "🏃 با کیف در می‌رم"), ("mine", "🎭 می‌گم مال خودمه"), ("write", "✍️ یه فکر دیگه دارم"))
OPENING_ASK = "بنویس با کیف و آقای کت‌وشلواری چی‌کار می‌کنی. هرچی باشه! مثلاً: کیف رو می‌ذارم رو سرم و خودم رو می‌زنم به خواب."
OPENING_ENDS = {
    "run": ("کیف رو زدی زیر بغل و پیچیدی تو بازار. آقای کت‌وشلواری تا سر کوچه دوید و وایساد که بند کفشش رو ببنده. "
            "کفشش بند نداشت."),
    "mine": ("گفتی «این کیف بابامه.» آقای کت‌وشلواری نفس‌نفس‌زنون پرسید «توش چیه؟» گفتی «تیک‌تاک.» "
             "یه کم فکر کرد، معذرت خواست و سوار همون اتوبوس شد."),
    "write": ("درست همون کاری رو کردی که تو سرت بود. آقای کت‌وشلواری وسط خیابون وایساد، سرش رو خاروند و "
              "یادش رفت دنبال کی می‌دوید."),
}
OPENING_REJECTED = "این یکی با قانون‌های شهر جور نیست. یه جور دیگه بنویس، یا یکی از این‌ها رو بزن:"
OPENING_KEPT = "خلاصه تو اون شلوغی کیف رو زدی زیر بغل و رفتی. آقای کت‌وشلواری هم گمت کرد."
OPENING_LEFT = "👜 کیف رو فعلاً ول کردی و رفتی سراغ کار خودت."
WEDDING = ("🍗 امشب تو تالار ته خیابون عروسیه و شامش مفصله. کسی تو رو نمی‌شناسه، ولی با این کت‌وشلوار "
           "دربون هم جلوت بلند می‌شه.")
BUTTON_WEDDING = "🍗 بریم شام عروسی"
FIRST_CARD = ("👇 این کارت اولین عملیاتته. هر خط یه مانعه و ✅ یعنی راهش رو داری.\n"
              "برای بقیه «🔍 شناسایی» رو بزن، یا فقط بنویس چی‌کار می‌کنی. آخرش «🎬 اجرای نقشه».")


def opening_end(story, wedding):
    lines = [story, "", f"⏰ چیزی که تیک‌تاک می‌کرد یه ساعت طلایی بود. سر چهارراه آبش کردی: +{fa(OPENING_PAY)} سکه.",
             "👔 یه کت‌وشلوار گرون هم تو کیف بود؛ آقاهه یدکش رو هم با خودش می‌برد. اون هم مال تو."]
    return "\n".join([*lines, "", WEDDING] if wedding else lines)


def rob_odds(coins):
    chance, most = ODDS[ROB_DIFFICULTY]
    need = needed(chance)
    return (f"🥷 جیب‌بری: جمع دو تاس {fa(need)} یا بیشتر ({fa(odds(need))}٪). اگه بگیره "
            f"{fa(min(most, int(coins * TARGET_SHARE)))} سکه مال تو؛ اگه نه، شاید بری زندان.")


def group_intro(name):
    return (f"سلام! این گروه از حالا یه محله‌ی شهر هرج‌ومرجه: «{name}».\n"
            "با سه نفر می‌شه یه سرقت گروهی زد؛ فقط حواستون باشه کی خیانت می‌کنه 👀")


def jobs(offers, energy):
    """`offers` are pairs of a difficulty and the text of a job."""
    lines = [f"چی‌کار کنیم؟ هر کار {fa(PLAN_COST)} انرژی می‌خواد، تو {fa(energy)} تا داری."]
    for difficulty, job in offers:
        need, reward = needed(ODDS[difficulty][0]), CITY_PAY[difficulty]
        lines.append(f"\n{LEVELS[difficulty]}: {job}\n"
                     f"💰 {fa(reward)} سکه، اگه جمع دو تاس {fa(need)} یا بیشتر بشه ({fa(odds(need))}٪)")
    return "\n".join(lines)


def throw(need, team=False):
    """The line above two Telegram dice."""
    return f"🎲 جمع دو تاس{' تیم' if team else ''} باید {fa(need)} یا بیشتر بشه. ببین چی میاد 👇"


def sum_line(dice):
    """Two dice and their total: ۴ + ۵ = ۹"""
    return f"{fa(dice[0])} + {fa(dice[1])} = {fa(sum(dice))}"


def rolling(odds):
    return f"⚖️ نظر داور: {LEVELS[odds.level]}، شانست {fa(odds.chance)}٪.\n{throw(odds.need)}"


def step_rolling(odds):
    """The odds of a step, under what the game understood from the text or the button."""
    what = (f"🥷 داری سعی می‌کنی «{odds.about}» رو مفتی جور کنی." if odds.move == "get" else
            f"🔍 داری درباره‌ی «{odds.about}» خبر جمع می‌کنی." if odds.about else
            "🔍 داری شناسایی می‌کنی.")
    return f"{what}\n🍀 این قدم شانس می‌خواد ({fa(odds.chance)}٪).\n{throw(odds.need)}"


def dice_line(outcome):
    if outcome.roll == TWENTY:
        return LEGEND if outcome.target_id else f"{LEGEND} جایزه‌ت دو برابر شد."
    if outcome.roll == ONE and not outcome.beginner:
        return DISASTER
    line = f"🎲 {sum_line(outcome.roll)} آوردی، {fa(outcome.need)} لازم بود."
    if outcome.beginner:
        return f"{line}\n{BEGINNER}"
    if not outcome.success and outcome.need - sum(outcome.roll) <= 2:
        return f"{line} {MISSED_BY.format(fa(outcome.need - sum(outcome.roll)))}"
    return line


def escape_rolling(need):
    return (f"🏃 نگهبان چرت می‌زنه. از دیوار می‌ری بالا… "
            f"اگه نشه، {fa(ESCAPE_PENALTY // 60)} دقیقه بیشتر می‌مونی.\n{throw(need)}")


def escaped(rolled, need, free):
    end = ("🔓 در رفتی! آزادی." if free else
           f"🚨 آژیر زدن و گرفتنت! {fa(ESCAPE_PENALTY // 60)} دقیقه به زندانت اضافه شد.")
    return f"🎲 {sum_line(rolled)} آوردی، {fa(need)} لازم بود.\n{end}"


def heist_rolling(target, need):
    return f"🏦 سرقت از {target}: رفتیم تو!\n{throw(need, team=True)}"


def heist_dice(result):
    return f"🎲 تیم {sum_line(result.roll)} آورد، {fa(result.need)} لازم بود."


def heist_not_now(wait):
    if isinstance(wait, str):
        return HEIST_IS_OPEN if wait == "open" else HEIST_OFF
    return HEIST_WAIT.format(fa(math.ceil(wait / 60)))


def _where(player, now):
    if player["jail_until"] > now:
        return "🚔"
    return "🏥" if player["hospital_until"] > now else "🛡" if player["protected_until"] > now else "👤"


def person_button(player, now):
    return f"{_where(player, now)} {player['nickname']} · {fa(player['coins'])}"


PEOPLE = "👥 سراغ کی بریم؟\n🛡 تازه‌وارده و امنه، 🚔 زندانه، 🏥 بیمارستانه."


def person(player, title, now):
    state = {"🚔": "\n🚔 الان زندانه.", "🏥": "\n🏥 الان بیمارستانه.",
             "🛡": "\n🛡 تازه‌وارده و فعلاً امنه."}.get(_where(player, now), "")
    return f"👤 {player['nickname']}" + (f" ({title})" if title else "") + \
           f"\n💰 {fa(player['coins'])} سکه{state}"


def coins_line(delta, bounty, links, bonus):
    line = f"💰 +{fa(delta)} سکه"
    if bounty:
        line += f"\n🎯 جایزه‌ی روی سرش هم مال تو: +{fa(bounty)}"
    if bonus:
        line += f"\n⛓ زنجیر محله {fa(links)} تایی شد ({fa(bonus)}٪ بیشتر)"
    return line


def chain_announcement(links):
    return f"⛓ زنجیر محله به {fa(links)} رسید! تا ۵ دقیقه یکی دیگه بزنه تا قطع نشه."


def victim_notice(actor, story, success, delta):
    end = f"−{fa(delta)} سکه" if success else "ولی تیرش خطا رفت."
    return f"🚨 {actor} سراغت اومد!\n\n{story}\n\n{end}"


def profile(player, neighborhood, title, energy, now):
    lines = [f"🪪 {player['nickname']}" + (f" ({title})" if title else ""),
             f"💰 {fa(player['coins'])} سکه", f"⚡ انرژی {fa(energy)} از {fa(ENERGY_MAX)}",
             f"🏘 {neighborhood}"]
    for column, label in (("jail_until", "🚔 زندان"), ("hospital_until", "🏥 بیمارستان")):
        if player[column] > now:
            lines.append(f"{label}: {fa(math.ceil((player[column] - now) / 60))} دقیقه")
    return "\n".join(lines)


def top(players, neighborhoods):
    lines = ["🏆 پولدارهای شهر:"]
    lines += [f"{fa(i)}. {row['nickname']}: {fa(row['coins'])}" for i, row in enumerate(players, 1)]
    if neighborhoods:
        lines.append("\n🏘 محله‌ها:")
        lines += [f"{fa(i)}. {row['name']}: {fa(row['coins'])}"
                  for i, row in enumerate(neighborhoods, 1)]
    return "\n".join(lines)


def bounty_placed(nickname, value):
    return f"🎯 جایزه روی سر {nickname} ثبت شد: {fa(value)} سکه."


def bailed(nickname):
    return f"🔓 {nickname} رو آزاد کردی. {fa(BAIL_COST)} سکه هم رفت."


def heist_open(target, members):
    lines = [f"🏦 سرقت از {target}!",
             "۳ دقیقه وقت دارید. نقشت رو انتخاب کن. حداقل ۳ نفر لازمه."]
    if members:
        team = "، ".join(f"{name} ({ROLE_NAMES[role]})" for name, role in members[:30])
        lines.append(f"\nتیم ({fa(len(members))} نفر): {team}")
    return "\n".join(lines)


def heist_choice(target, count):
    return (f"🤫 سرقت از {target} با {fa(count)} نفر: وقت انتخابه!\n"
            "۱ دقیقه وقت دارید. وفادار می‌مونی یا خیانت می‌کنی؟ هیچ‌کس نمی‌بینه.")


def _some(names, limit=20):
    """A list of names that stays short when the crew is huge."""
    more = len(names) - limit
    listed = "، ".join(names[:limit])
    return f"{listed} و {fa(more)} نفر دیگه" if more > 0 else listed


def heist_result(target, result, names):
    jailed = _some([names[p] for p in result.jailed])
    if not result.success:
        fell = FELL_ONE if len(result.jailed) == 1 else FELL_MANY
        ending = fell.format(jailed) if jailed else "ولی همه فرار کردن."
        if result.traitors:
            count = len(result.traitors)
            sold_out = SOLD_OUT_ONE if count == 1 else SOLD_OUT_MANY.format(fa(count))
            ending = f"{ending}\n{sold_out}"
        return f"❌ سرقت از {target} لو رفت. {ending}"
    if not result.traitors:
        return (f"✅ سرقت از {target} گرفت! همه وفادار موندن و "
                f"{fa(result.loot)} سکه تقسیم شد.")
    if len(result.traitors) == 1:
        return (f"💔 سرقت از {target} گرفت، ولی یکی ما رو فروخت و کل "
                f"{fa(result.loot)} سکه رو برد!")
    ending = "بقیه پول رو تقسیم کردن." if result.shares else "هیچ‌کس پولی نبرد."
    return (f"🚔 سرقت از {target} گرفت، ولی خائن‌ها همدیگه رو لو دادن: "
            f"{jailed} رفتن زندان. {ending}")


def betrayal_verdict(outcome, name):
    if outcome.punished is None:
        return "⚖️ رأی‌ها به جایی نرسید. خائن قسر در رفت."
    if outcome.correct:
        return f"⚖️ درست زدید! خائن {name} بود. {fa(outcome.returned)} سکه برگشت و رفت زندان."
    return f"⚖️ اشتباه زدید! {name} بی‌گناه رفت زندان و خائن واقعی داره می‌خنده."


def lawsuit(plaintiff, defendant, story):
    return (f"⚖️ دادگاه شهر: {plaintiff} از {defendant} شکایت کرده.\n\n{story}\n\n"
            "رأی بدید. ۵ دقیقه وقت دارید.")


def lawsuit_verdict(outcome, defendant):
    if outcome.punished is None:
        return f"⚖️ {defendant} تبرئه شد."
    return f"⚖️ {defendant} گناهکار شد! {fa(outcome.returned)} سکه برگشت و رفت زندان."


def city_open(counts):
    lines = [f"🚛 ماشین پول وسط شهر خراب شده! {fa(CITY_POT)} سکه توشه.",
             "۵ دقیقه وقت دارید. هر محله بیشتر بریزه، شانسش بیشتره."]
    lines += [f"• {name}: {fa(count)} نفر" for name, count in counts]
    return "\n".join(lines)


def city_result(winner, share):
    if winner is None:
        return "🚛 ماشین پول دست‌نخورده رفت. هیچ محله‌ای نجنبید."
    return f"🚛 ماشین پول به «{winner}» رسید: {fa(CITY_POT)} سکه، نفری {fa(share)}."


def report_notice(action_id, story, author):
    lines = ["🚩 یه خبر گزارش شده" + (f" (از {author})" if author else ""), "", story[:1000], "",
             f"/hide {action_id}"]
    if author:
        lines.append(f"/ban #{action_id}")
    return "\n".join(lines)


SQUARE_GATE = 10  # people an evening; four such evenings in a week open the square for everybody


def _square_stats(week):
    if week is None:
        return ()
    good = sum(people >= SQUARE_GATE for people in week["nights"])
    return (f"🌙 میدون، نفرهای ۷ شب آخر: {'، '.join(map(fa, week['nights']))}",
            f"دست‌کم {fa(SQUARE_GATE)} نفر: {fa(good)} شب از ۷، دو شب یا بیشتر اومدن: {fa(week['regulars'])} نفر، "
            f"دست‌ها: {fa(week['together'])} با هم، {fa(week['alone'])} با نگهبان شب")


def _crew_stats(week, share):
    if week is None:
        return ()
    return (f"🧌 نوچه‌ها در ۷ روز: {fa(week['free'])} بار زندان، {fa(week['look'])} بار شناسایی. "
            f"کُری‌بازهایی که نوچه به کار گرفتن: {share(week['used'])}",)


def stats(numbers):
    def share(value):
        return f"{fa(value[0])}٪ از {fa(value[1])}" if value else "هنوز داده نداریم"

    layers = "، ".join(f"لایه‌ی {fa(layer)}: {fa(count)}" for layer, count in numbers["layers"])
    return "\n".join((
        f"👥 بازیکنانی که بازی کرده‌اند: {fa(numbers['players'])}",
        f"امروز: {fa(numbers['today'])}، ۷ روز اخیر: {fa(numbers['week'])}",
        f"برگشت روز بعد: {share(numbers['next_day'])}",
        f"برگشت بعد از یک هفته: {share(numbers['next_week'])}",
        f"🏘 محله‌های فعال در ۷ روز: {fa(numbers['neighborhoods'])}",
        f"گروه‌هایی که بات رو برداشتن: {fa(numbers['removed'])}",
        f"نقشه‌ی روز، حل‌کرده‌های امروز: {share(numbers['daily'])}",
        f"تازه‌واردهایی که با کارت یه دوست اومدن: {fa(numbers['invited'])}",
        f"🥊 کُری: {fa(numbers['dares']['cards'])} کارت، {fa(numbers['dares']['finished'])} تموم‌شده، "
        f"{fa(numbers['dares']['people'])} نفر",
        f"تلافی تا ۲۴ ساعت بعد از هر کُری: {share(numbers['dares']['rate'])}",
        *_square_stats(numbers.get("square")),
        *_crew_stats(numbers.get("crew_jobs"), share),
        f"حمله‌هایی که جواب زنده گرفتن: {share(numbers['answered'])}",
        f"میانه‌ی اعضای هر سرقت: {fa(numbers['crew'])}",
        f"نقشه‌ها به تفکیک لایه‌ی داور: {layers or 'هنوز نقشه‌ای نیست'}",
        f"گزارش به ازای هر ۱۰۰ خبر: {fa(numbers['reports'])}",
        operation_stats(*numbers["jobs"]),
        f"شروع عملیات دوم تا یک هفته: {share(numbers['again'])}"))


# ---- operations

BUTTON_SCOUT = "🔍 شناسایی"
BUTTON_GYM = "🏋️ باشگاه"
BUTTON_SHOP = "🛒 بازار"
BUTTON_GO = "🎬 اجرای نقشه"
BUTTON_DROP = "🗑 بی‌خیال این کار"
BUTTON_CARD = "🔙 برگرد به کار"
BUTTON_BACK = "🔙 برگرد به بازار"
BUTTON_GRAB = f"🥷 کش برو (شانس {fa(odds(needed(GRAB_CHANCE)))}٪)"
BUTTON_WENT = "⚡ بی‌نوشتن برو"
BUTTON_RUN = "🏃 فقط بدو!"
BUTTON_EARLY = "🎬 همینو اجرا کن"
BUTTON_ALL = "✅ همه‌ش رو انجام بده"
BUTTON_CELL_TALK = "🤫 گپ با هم‌سلولی"
BUTTON_CELL_TRAIN = "💪 شنا رفتن تو سلول"
BUTTON_CELL_PLAN = "🧠 نقشه کشیدن تو سلول"
CELL_CARD = "🚔 تا آزاد نشی نمی‌تونی قدمی برداری، ولی این کار دیگه مال توئه. فکر کن از هر مانع چطور رد می‌شی."
CELL_PLAN = ("🧠 تو سلول وقت زیاده. یه کار بردار، مانع‌هاش رو ببین و نقشه‌ش رو بکش؛ شاید هم‌سلولیت هم یه چیزی "
             "ازش بدونه. اجراش می‌مونه برای بیرون.")

HIDDEN_LEFT = "👀 حس می‌کنی یه مانع دیگه هم هست که هنوز ندیدیش. شناسایی کن."
TICK_MEANS = "✅ یعنی راهش رو داری؛ موقع اجرا باید تو نقشه‌ت ازش اسم ببری."
DROPPED = "بی‌خیالش شدی. وسیله‌ها و مهارت‌هات سر جاشه."
NEW_SCENE = "🆕 این کار رو هیچ‌کس تا حالا تو شهر نکرده بود! از حالا بقیه هم می‌تونن سراغش برن."
NO_MODEL_GOAL = "داور الان جواب نمی‌ده و انرژیت کم نشد. چند دقیقه بعد دوباره بنویس، یا فعلاً یکی از این‌ها رو بردار:"
NO_MODEL_STEP = ("داور الان در دسترس نیست؛ این قدم انجام نشد و انرژی، پول و وسایلت تغییر نکرد. "
                 "پیام رو پشت‌سرهم نفرست؛ با دکمه‌های کارت ادامه بده یا چند دقیقه بعد دوباره امتحان کن.")
NO_MODEL_FINAL = ("داور نتونست نقشه‌ت رو بخونه؛ این اجرا انجام نشد و انرژی و وسایلت سر جاشه. "
                  "پیام رو پشت‌سرهم نفرست؛ چند دقیقه بعد «🎬 اجرای نقشه» رو بزن و همین نقشه رو دوباره بفرست؛ "
                  "تاسی هم نریختیم.")
UNCLEAR = ("🤔 درست نفهمیدم می‌خوای چی‌کار کنی و چیزی ازت کم نشد. یه جور دیگه بنویس؛ مثلاً "
           "«ممد قفل‌ساز رو استخدام می‌کنم» یا «یه نردبون جور می‌کنم».")
NOT_ALL = "سکه‌ت به همه‌ش نمی‌رسه؛ به ترتیب می‌رم جلو و هرجا نشد وامی‌ستم."
CHASE_REJECTED = "داور این متن رو قبول نکرد. پلیس هنوز دنبالته؛ یه جور دیگه بنویس!"
TOO_LATE = "⏰ دیر جنبیدی و مجبور شدی بی‌نقشه بدویی."
WRITTEN_OFFER = f"✍️ اگه خودت بنویسی و ببری، {fa(WRITTEN_BONUS)}٪ سکه‌ی بیشتر می‌گیری."
WRITTEN_PAID = f"✍️ پاداش نوشتن نقشه ({fa(WRITTEN_BONUS)}٪ بیشتر) هم توش حساب شده."
NOTHING_YET = "هنوز هیچی"
CLEVER = "برای اونی که هیچی نداری یه فکر بکر بنویس؛ نصفش رو حل می‌کنه."
ALL_TICKED = f"برای هرچی می‌بینی یه راه داری. وقت «{BUTTON_GO}»ه."


def ask_go(job, claims, have):
    """The last screen before the dice: this job, with what the player has for each obstacle."""
    lines = [f"🎬 لحظه‌ی اجراست ({fa(GO_COST)} انرژی). اینا جلوتن:", ""]
    for index in job.seen:
        way = called(have[claims[index]]) if index in claims else NOTHING_YET
        lines.append(f"{'✅' if index in claims else '▫️'} {job.card['obstacles'][index]['name']}\n     ↳ {way}")
    if len(job.seen) < len(job.card["obstacles"]):
        lines.append(HIDDEN_LEFT)
    return "\n".join([
        *lines, "",
        "تو یه پیام بنویس چطور از پس تک‌تکشون برمیای و از چی استفاده می‌کنی. "
        "چیزی که اسمش رو نیاری به حساب نمیاد، حتی اگه داشته باشیش.",
        *([CLEVER] if len(claims) < len(job.card["obstacles"]) else []),
        WRITTEN_OFFER, "",
        f"حوصله‌ی نوشتن نداری؟ «{BUTTON_WENT}» رو بزن تا هرچی داری خودکار به کار بره."])


EARLY_PLAN = (f"📝 این یه نقشه‌ی کامله، نه یه قدم آماده‌سازی. نگهش داشتم.\n"
              f"اگه آماده‌ای، همینو اجرا کن ({fa(GO_COST)} انرژی). اگه نه، اول آماده‌تر شو؛ دکمه می‌مونه.\n"
              f"{WRITTEN_OFFER}")
LONG_PLAN = (f"📝 این یه نقشه‌ی کامله، ولی از {fa(PLAN_LIMIT)} حرف بلندتره. "
             f"کوتاهش کن، «{BUTTON_GO}» رو بزن و بفرستش.")

_STARS = "⭐"
_MARKS = {"solved": "✅", "idea": "💡", "weak": "⚠️", "open": "❌"}


def scene_button(card):
    return f"{_STARS * card['tier']} {card['title']}"


def scenes(offers):
    """Scenes of the city: pairs of an id and a card."""
    lines = ["🏙 کارهای درست‌وحسابی شهر (دیدنشون مجانیه؛ آمادگی می‌خوان و پولشون بیشتره):"]
    for _, card in offers:
        lines.append(f"\n{scene_button(card)}: {card['line']}\n💰 {fa(reward(card))} سکه")
    return "\n".join(lines)


def _place(hood, scene):
    """Where a job is, and whether the people there have learned something."""
    if not scene.get("wins"):
        return f"📍 {hood}"
    return f"📍 {hood}؛ تا حالا {fa(scene['wins'])} بار انجام شده" + (" و راه‌های قبلی رو بستن." if scene.get("past") else ".")


def card(job, claims, have, names, coins, energy, hood=""):
    """The job card. `claims` are the obstacles that the player can already solve, and `hood` is
    the neighborhood where the job is."""
    scene = job.card
    lines = [f"{_STARS * scene['tier']} {scene['title']}", scene["line"],
             *([_place(hood, scene)] if hood else []),
             FREE_PRIZE.format(scene["frees"]["name"]) if scene.get("frees") else f"💰 {fa(reward(scene))} سکه",
             "", "مانع‌ها:"]
    if scene.get("who"):
        lines.insert(2, f"👤 {scene['who']['name']}، {scene['who']['role']}")
    hints = {}
    for hint in job.hints:
        obstacle, place = map(int, hint.split("."))
        solution = scene["obstacles"][obstacle]["solutions"][place]
        if f"t{solution['id']}" not in have:
            need = f" (سطح {fa(solution['level'])})" if solution["type"] == "skill" else ""
            hints.setdefault(obstacle, []).append(names[solution["id"]] + need)
    brought = {}  # obstacle -> what the player got for it, although the scene does not list it
    for ref, thing in have.items():
        place = job.offers.get(ref[1:], {}).get("place") if ref[0] == "t" else None
        if (place in job.seen and place not in claims and ref not in claims.values() and thing["type"] != "skill"
                and int(ref[1:]) not in scene["obstacles"][place].get("closed", ())):
            brought.setdefault(place, {})[ref] = called(thing)
    for index in job.seen:
        obstacle = scene["obstacles"][index]
        name = obstacle["name"]
        if index in claims:
            lines.append(f"✅ {name}\n     ↳ {called(have[claims[index]])}")
        else:
            lines.append(f"▫️ {name}")
            if obstacle.get("closed"):
                lines.append(f"     🔧 دیگه جواب نمی‌ده: {'، '.join(names[i] for i in obstacle['closed'])}")
            if only_training(obstacle):
                needs = " یا ".join(f"{names[s['id']]} سطح {fa(s['level'])}" for s in obstacle["solutions"])
                lines.append(f"     💪 فقط با تمرین تو باشگاه: {needs}")
            elif index in brought:
                lines.append(f"     🎒 «{'» و «'.join(brought[index].values())}» رو برای این آوردی؛ تو نقشه‌ت بگو چی‌کار می‌کنه.")
            elif index in hints:
                lines.append(f"     💡 می‌گن با این می‌شه: {'، '.join(hints[index])}")
    if len(job.seen) < len(scene["obstacles"]):
        lines.append(HIDDEN_LEFT)
    if claims:
        lines += ["", TICK_MEANS]
    spare = [called(thing) for ref, thing in have.items()
             if thing["type"] in ("tool", "helper") and ref not in claims.values()
             and not any(ref in things for things in brought.values())]
    if spare:
        lines += ["", f"🎒 همراهته: {'، '.join(spare)}. اگه به درد مانعی می‌خوره، موقع اجرا تو نقشه‌ت بنویس."]
    secrets = [have[ref]["name"] for ref in job.found]
    if secrets:
        lines += ["", "🤫 چیزایی که فهمیدی:", *(f"• {secret}" for secret in secrets)]
    left = next((scene["obstacles"][index]["name"] for index in job.seen if index not in claims), None)
    lines += ["", f"⚡ انرژی {fa(energy)}، 💰 {fa(coins)} سکه"]
    if left:
        lines.append(f"قدم بعدی رو با دکمه‌ها بردار، یا خودت بنویس با این چی‌کار می‌کنی: «{left}». کسی رو بیار، چیزی جور کن یا "
                     f"پرس‌وجو کن. هر قدم {fa(STEP_COST)} انرژی. آماده که شدی: {BUTTON_GO}.")
    elif len(job.seen) == len(scene["obstacles"]):
        lines.append(ALL_TICKED)
    return "\n".join(lines)


def _rolled(step):
    return f"🎲 {sum_line(step.roll)} آوردی، {fa(step.need)} لازم بود."


def finding(step):
    """What a scout brought back."""
    if not step.ok:
        return f"{_rolled(step)} چیزی دستگیرت نشد." + (f"\n{JAILED}" if step.jailed else "")
    if step.what == "obstacle":
        return f"🔍 یه مانع تازه پیدا کردی: {step.text}"
    if step.what == "secret":
        return f"🤫 کشف شد: {step.text}"
    return f"💡 شنیدی با «{step.text[0]}» می‌شه از پس این براومد: {step.text[1]}"


scouted = finding


def bought(thing):
    """What was paid, under the story that the model told about it."""
    cost = fa(COSTS[thing["cost"]])
    fact = (f"🤝 {thing['name']} با {cost} سکه پایه شد." if thing["type"] == "helper" else
            f"🛒 {thing['name']} رو خریدی. {cost} سکه رفت.")
    return f"{thing['line']}\n{fact}" if thing["line"] else fact


def grabbed(thing, step):
    if step.ok:
        return f"🥷 {thing['name']} رو مفتی جور کردی!"
    return f"{_rolled(step)} {thing['name']} جور نشد." + (f"\n{JAILED}" if step.jailed else "")


def trained(name, result):
    if result.raised:
        return f"💪 {name} رفت روی سطح {fa(result.level)}!"
    return f"🏋️ تمرین {name}: {fa(result.progress)} از {fa(TRAININGS)} تا سطح بعدی."


def coached(name, level):
    return f"💪 با مربی، {name} رفت روی سطح {fa(level)}!"


def several(moves, costs, coins):
    """How the game understood a text with several moves, before anything happens. `costs` holds
    the price of each move in coins."""
    lines = [f"📝 فهمیدم {fa(len(moves))} تا کار می‌خوای بکنی:"]
    for number, (move, cost) in enumerate(zip(moves, costs), 1):
        name = move["alias"] or (move["thing"] or {}).get("name")
        verb = "استخدام" if move["thing"] and move["thing"]["type"] == "helper" else "خریدن"
        about = f"خبر گرفتن از «{move['about']}»" if move.get("about") else "شناسایی"
        lines.append(f"{fa(number)}. " + {
            "buy": f"🛒 {verb} «{name}» ({fa(cost)} سکه)", "get": f"🥷 مفتی جور کردن «{name}» (شانسی)",
            "scout": f"🔍 {about} (شانسی)", "train": f"🏋️ تمرین {name}"}[move["move"]])
    lines += ["", f"روی هم {fa(len(moves) * STEP_COST)} انرژی" + (f" و {fa(sum(costs))} سکه." if sum(costs) else ".")]
    if coins < sum(costs):
        lines.append(NOT_ALL)
    return "\n".join([*lines, "اگه منظورت این نبود، یه جور دیگه بنویس."])


def door(knock):
    return (f"📱 یه پیام از {knock['from']}:\n«{knock['message']}»\n\n"
            f"🗝 یه راه تازه برای «{knock['obstacle']}»:\n{knock['secret']}\n"
            "تو نقشه‌ی بعدیت ازش استفاده کن.")


def reply_note(reply):
    """What came out of a text: the story of the model, then the facts of the game."""
    if reply.status == "refused":
        return f"⏹ {REFUSED[reply.code]}"
    if reply.status == "started":
        return NEW_SCENE if reply.new else ""
    fact = (finding(reply.step) if reply.move == "scout" else
            grabbed(reply.thing, reply.step) if reply.move == "get" else
            bought(reply.thing) if reply.move == "buy" else
            trained(reply.thing["name"], reply.training))
    return f"{reply.text}\n{fact}".strip()


def train_button(name):
    return f"🏋️ تمرین {name}"


def coach_button(cost):
    return f"💸 مربی، {fa(cost)} سکه"


def gym(skills, note=""):
    lines = [note, ""] if note else []
    lines.append(f"🏋️ باشگاه\nهر مهارت روزی یه تمرین، {fa(TRAININGS)} تمرین یه سطح. "
                 f"اگه {fa(FORGET_AFTER // DAY)} روز تمرین نکنی، پیشرفت نیمه‌کاره‌ت صفر می‌شه. "
                 f"مربی همون لحظه یه سطح می‌بردت بالا، ولی هر {fa(COACH_EVERY // DAY)} روز یه بار.\n")
    for row in skills:
        bar = "▰" * row["level"] + "▱" * (TOP_LEVEL - row["level"])
        half = f" ({fa(row['progress'])} از {fa(TRAININGS)})" if row["progress"] else ""
        lines.append(f"{bar} {row['name']}{half}")
    return "\n".join(lines)


def shop(coins):
    return (f"🛒 بازار ({fa(coins)} سکه داری)\n"
            "همه‌ی این‌ها به دردت نمی‌خوره؛ خودت حدس بزن کدوم کارت رو راه می‌ندازه. ⭐ یعنی خبرش رو شنیدی.")


def item_button(thing, owned, hinted):
    sign = "✅" if owned else "⭐" if hinted else "🤝" if thing["type"] == "helper" else "📦"
    return f"{sign} {thing['name']} · {fa(COSTS[thing['cost']])}"


def item(thing, coins):
    """A thing on offer, with what it costs and what the player has."""
    cost = COSTS[thing["cost"]]
    price = f"💰 قیمتش {fa(cost)} سکه‌ست و تو {fa(coins)} سکه داری."
    if coins < cost:
        price += f" {fa(cost - coins)} سکه کم داری."
    if thing["type"] == "helper":
        return f"🤝 {thing['name']}\nفقط برای همین کار باهاته.\n\n{price}"
    uses = "سه تا کار دووم میاره." if thing["strong"] else "یه بار مصرفه."
    ride = " موقع فرار هم به درد می‌خوره." if thing["vehicle"] else ""
    return (f"📦 {thing['name']}\n{uses}{ride} اگه کار خراب بشه، از دستت می‌ره.\n\n{price}\n"
            f"می‌تونی {'بخریش، یا ' if coins >= cost else ''}شانست رو امتحان کنی و مفتی جورش کنی "
            "(اگه نشه، یه انرژی رفته).")


def buy_button(thing):
    verb = "استخدامش کن" if thing["type"] == "helper" else "بخرش"
    return f"{verb} ({fa(COSTS[thing['cost']])} سکه)"


def _mark_lines(result):
    """Each obstacle and how it goes, with its beat of the story when that is told already."""
    told = list(result.told)  # in the order of the story

    def place(item):
        return told.index(item[0]) if item[0] in told else len(told)
    ends = {"solved": " ({})", "weak": " ({} هنوز کافی نیست)", "idea": " (فکر بکر، نصفه)", "open": ""}
    return "\n".join(f"{_MARKS[mark.state]} {mark.name}{ends[mark.state].format(mark.how)}"
                     + (f"\n     {result.told[index]}" if index in result.told else "")
                     for index, mark in sorted(enumerate(result.marks), key=place))


def operation_rolling(result):
    start = f"🎬 {result.open}\n\n" if result.open else ""
    return f"{start}{_mark_lines(result)}\n\nشانست {fa(result.chance)}٪ شد.\n{throw(result.need)}"


def _dice(result):
    if result.roll == ONE:
        return DISASTER
    if result.doubled:
        return f"{LEGEND} جایزه‌ت دو برابر شد."
    line = f"🎲 {sum_line(result.roll)} آوردی، {fa(result.need)} لازم بود."
    if not result.near and sum(result.roll) < result.need <= sum(result.roll) + 2:
        line += " " + MISSED_BY.format(fa(result.need - sum(result.roll)))
    return line


def _lead(lead):
    if lead.what == "obstacle":
        return f"حواست به این هم باشه: {lead.text}"
    if lead.what == "secret":
        return f"درباره‌ی «{lead.obstacle}»: {lead.text}"
    return f"می‌گن با «{lead.text}» می‌شه از پس این براومد: {lead.obstacle}"


def cell_talk(lead):
    return f"🤫 هم‌سلولیت دور و برش رو پایید و یواش گفت:\n{_lead(lead)}"


def cell_train(result):
    return f"💪 تا نگهبان برگرده، کف سلول شنا رفتی.\n{trained('زور', result)}"


def _rest(result):
    """The part of the story that the player has not read above the dice."""
    return result.story.removeprefix(result.before).strip() or result.story


def operation_result(result):
    # the obstacles are in the message above the dice
    sign = "😬 " if result.near else "✅ " if result.success else "❌ "
    lines = [_dice(result), "", sign + _rest(result), ""]
    if result.near:
        lines += [f"نقشه‌ت فقط یه امتیاز کم آورد و پلیس بو برد! ولی {_carried(result.reward)}.",
                  "🚨 پلیس دنبالته! ۱۰ دقیقه وقت داری بنویسی چطور در می‌ری."]
    elif result.chase:
        left = (result.marks[result.broke] if result.broke is not None else
                next(mark for mark in result.marks if mark.state != "solved")).name
        lines += [f"💰 {_carried(result.reward)}، ولی از پس این برنیومدی: {left}.",
                  "🚨 پلیس دنبالته! ۱۰ دقیقه وقت داری بنویسی چطور در می‌ری."]
    elif result.success:
        lines.append(_paid(result))
    else:
        if result.broke is not None:  # the story alone may leave it open
            lines.append(f"کار سر این خراب شد: {result.marks[result.broke].name}.")
        if result.penalty:
            lines.append(JAILED)
        lines.append("چیزایی که فهمیدی یادته و کارت هنوز بازه. وسیله‌هایی که بردی از دستت رفت.")
        if result.door:
            lines.append(f"\n🚪 ولی یه چیز تازه دستت اومد. {_lead(result.door)}")
    if result.bonus:
        lines.append(WRITTEN_PAID)
    return "\n".join([*lines, *remembered(result.change)])


def remembered(change):
    """What a neighborhood did after somebody won there."""
    if not change:
        return []
    lines = ["", f"🔧 {change['hood']} این رو یادش می‌مونه:"]
    for closed in change["closed"]:
        lines.append(f"• «{closed['way']}» دیگه جواب نمی‌ده." if closed["secret"] else
                     f"• برای «{closed['obstacle']}» دیگه «{closed['way']}» به کار نمیاد.")
    if change["person"]:
        lines.append(f"• {change['old_person']} اخراج شد. حالا {change['role']} شده {change['person']}.")
    if change["added"]:
        lines.append(f"• یه مانع تازه هم گذاشتن: {change['added']}.")
    harder = "کار نفر بعدی سخت‌تره، ولی پولش شده" if change["closed"] or change["added"] else "پولش برای نفر بعدی شده"
    return [*lines, f"{harder} {fa(change['pay'])} سکه."]


BUTTON_OFFICES = "💼 نقش‌های محله"
BUTTON_LET_GO = "🤷 بی‌خیال، بذار بزنه"
BUTTON_PLACES = "📍 یه محله‌ی دیگه"
MOVED_JOB = "📍 رفتی سراغ این محله. مانع‌هاش ممکنه فرق کنه."
OFFICE_ENDED = "💼 یه هفته‌ت تموم شد و نقشت آزاد شد. حقوقت رو کامل گرفتی. اگه هنوز می‌خوایش، دوباره بگیرش."
RAID_BACK = "نقشه‌ت اجرا نشد. انرژیش برگشت و کارت سر جاشه."
RAID_RUNS = "🏃 زد و در رفت! پلیس دنبالشه. تا تکلیفش معلوم بشه، هنوز سر جاتی."


def weakness(text):
    return f"😳 ضعفت (فقط خودت می‌دونی): {text}."


def office_button(role):
    return f"💼 {role} شو ({fa(OFFICE_PRICE)} سکه)"


def offices(hood, rows, own, now):
    """The offices of a neighborhood; `rows` are (scene id, title, role, the holder or None)."""
    lines = [f"💼 نقش‌های {hood}:", ""]
    for scene_id, _, role, holder in rows:
        if own and holder and holder["player_id"] == own["player_id"]:
            days = max(1, math.ceil((own["until"] - now) / 86400))
            lines.append(f"• {role}: خودت، {fa(days)} روز دیگه")
        else:
            lines.append(f"• {role}: {holder['nickname'] if holder else 'خالیه'}")
    return "\n".join([*lines, "", (
        f"نقش یه هفته مال توئه و روزی {fa(OFFICE_PAY)} سکه حقوق داره. وقتی یکی بخواد به محل کارت بزنه، خبردار می‌شی و "
        f"{fa(GUARD_SECONDS // 60)} دقیقه وقت داری جلوش رو بگیری. اگه موفق بشه، نقشت می‌پره.")])


def office_taken(role, hood):
    return (f"💼 تبریک! از الان {role} {hood} تویی.\n"
            f"روزی {fa(OFFICE_PAY)} سکه حقوق می‌گیری. حواست به پیام‌ها باشه: اگه یکی بخواد به محل کارت بزنه، "
            f"{fa(GUARD_SECONDS // 60)} دقیقه وقت داری نگهبان بذاری.")


def office_news(nickname, role):
    return f"💼 {nickname} شد {role} محله! هرکی می‌خواد سراغش بره، بدونه که خبردار می‌شه."


def ousted(role):
    return f"💥 کارشون رو کردن و از دستت در رفتن! دیگه {role} نیستی. از «{BUTTON_OFFICES}» می‌تونی دوباره شروع کنی."


def ousted_news(nickname, role):
    return f"💥 {nickname}، {role} محله، رودست خورد و برکنار شد. جاش خالیه!"


def raid_waits(nickname, role):
    return (f"🚨 {nickname}، {role}، بو برده! حداکثر {fa(GUARD_SECONDS // 60)} دقیقه وقت داره جلوت رو بگیره. "
            "تاس بعدش می‌افته و خودم خبرت می‌کنم.")


def robbery_alarm(title):
    return (f"🚨 همین الان یکی داره به محل کارت می‌زنه: «{title}»!\n"
            f"{fa(GUARD_SECONDS // 60)} دقیقه وقت داری. نگهبان رو کجا بذارم؟\n"
            "🛡 یعنی خودت فوت و فنش رو بلدی و اون‌جا دو برابر اثر داره.")


def guard_button(name, fits):
    return f"{'🛡' if fits else '👮'} {name}"


def guard_set(off):
    return f"👮 نگهبان رفت سر جاش. شانس دزد {fa(off)}٪ کم شد. صبر کن..." if off else "🤷 باشه، گذاشتیم به حال خودش..."


def raid_answer(off):
    return f"👮 نگهبان گذاشت و شانست {fa(off)}٪ کم شد." if off else "😴 کسی جلوت رو نگرفت."


def raid_stopped(guarded, paid):
    text = "🎉 جلوش رو گرفتی! دزد دست خالی رفت." if guarded else "😮 شانس آوردی! خودش خراب کرد و دست خالی رفت."
    return text + (f"\n💰 +{fa(paid)} سکه پاداش." if paid else "")


def places(title):
    return f"📍 «{title}» رو تو کدوم محله انجام می‌دی؟ هرجا مانع‌ها و پولش فرق داره."


def place_button(hood, pay, holder):
    return f"{hood}، {fa(pay)} سکه" + (f"، دست {holder}" if holder else "")


def _carried(reward):
    """What the player has, with the police behind."""
    return f"کیسه با {fa(reward)} سکه دستته" if reward else "رفیقت کنارته"


def _paid(result):
    if result.freed:
        return (FREED if result.freed["free"] else FREED_LATE).format(result.freed["name"])
    return coins_line(result.delta, 0, result.links, chain_bonus(result.links))


def chase(job, now):
    minutes = max(1, math.ceil((job.ends_at - now) / 60))
    return (f"🚨 پلیس دنبالته و {_carried(job.chase['reward'])}!\n"
            f"{fa(minutes)} دقیقه وقت داری بنویسی چطور در می‌ری، یا فقط بدو.")


def flee_rolling(result):
    return f"🏃 شانس فرارت {fa(result.chance)}٪ شد.\n{throw(result.need)}"


def flee_result(result):
    lines = [_dice(result), "", ("🚨 " if result.caught else "✅ ") + _rest(result), ""]
    if result.caught and result.reward:
        lines.append("نصف پول رو پلیس برداشت.")
    lines.append(_paid(result))
    if result.bonus:
        lines.append(WRITTEN_PAID)
    if result.caught:
        lines.append(JAILED)
    return "\n".join([*lines, *remembered(result.change)])


# ---- the crew

BUTTON_CREW = "🧌 نوچه‌هام"


def crew_free_label(count):
    return f"🧌 یه نوچه بره جات ({fa(count)} تا داری)"


def crew_look_label(count):
    return f"🧌 نوچه بره شناسایی ({fa(count)} تا داری)"


def crew_line(count):
    return f"🧌 نوچه: {fa(count)}"


def _crew_left(count):
    return f"{fa(count)} تا نوچه مونده." if count else "دیگه نوچه‌ای نمونده."


def crew_freed(count):
    return f"🧌 نوچه‌ت گفت «کار من بود» و رفت تو. تو آزادی! {_crew_left(count)}"


def crew_looked(lead, count):
    return f"🧌 نوچه‌ت رفت و با خبر برگشت:\n{_lead(lead)}\n{_crew_left(count)}"


def crew_screen(count, left):
    """How many there are, what they do, and how many jobs are left today."""
    has = f"🧌 {fa(count)} تا نوچه داری." if count else "🧌 الان هیچ نوچه‌ای نداری."
    jobs = min(count, left)
    today = (f"امروز {'یه' if jobs == 1 else f'{fa(jobs)} تا'} کار دیگه می‌تونی ازشون بکشی.\n" if jobs else
             "امروز دیگه نا ندارن. از ۳:۳۰ صبح دوباره می‌رن.\n" if count else "")
    return (f"{has}\n\n"
            "هر کدوم یه کار برات می‌کنه و می‌ره:\n"
            "• می‌ره جات زندان و همون لحظه آزاد می‌شی.\n"
            "• می‌ره شناسایی و حتماً یه چیزی از کارت می‌فهمه، بی‌تاس و بی‌انرژی.\n\n"
            f"{today}نوچه رو تو کُری می‌بری یا می‌بازی. "
            f"شنبه‌ها هر کی کمتر از {fa(CREW_START)} تا داره، دوباره {fa(CREW_START)} تا داره.")


def belongings(skills, tools):
    lines = ["", "💪 " + "، ".join(f"{row['name']} {fa(row['level'])}" for row in skills)]
    if tools:
        lines.append("🎒 " + "، ".join(
            row["name"] + (f" ({fa(row['uses'])} بار دیگه)" if row["uses"] > 1 else "") for row in tools))
    return "\n".join(lines)


def scene_report(scene_id, card):
    obstacles = "\n".join(f"• {o['name']}" for o in card["obstacles"])
    return (f"🚩 این کار شهر گزارش شد:\n{card['title']}\n{card['line']}\n{obstacles}\n\n"
            f"برای برداشتنش: /drop {scene_id}")


def owner_scenes(rows):
    lines = [f"{row['id']}. {row['title']} ({fa(row['tier'])}) از {row['nickname']}"
             + (" 🚫" if row["hidden"] else "") for row in rows]
    return "کارهای تازه‌ای که بازیکن‌ها ساختن:\n" + ("\n".join(lines) or "هنوز هیچی.") + \
           "\n\nبرای برداشتن: /drop شماره"


def operation_stats(started, won):
    return f"🎬 عملیات شروع‌شده: {fa(started)}، موفق: {fa(won)}"


# ---- a player against a player

BUTTON_FIGHT = "⚔️ برو سراغش"
BUTTON_STUDY = "🔍 ضعفش رو پیدا کن"
BUTTON_PURSUE = f"🏃 برو دنبالش ({fa(PURSUIT_COST)} انرژی)"
BUTTON_FREE = "🪓 فراریش بده"
BUTTON_WATCH = "🛡 نگهبانت"
BUTTON_QUIET = {False: "🔕 مزاحمم نشو", True: "🔔 دوباره خبرم کن"}
ENERGY_BACK = "انرژیت برگشت."
FACED = "⚔️ خب، ببینیم چی می‌شه..."
ANSWER_REJECTED = "داور این جواب رو قبول نکرد و هنوز وقت داری. یه جور دیگه بنویس، یا یکی از این‌ها رو بزن:"
FREE_CARD = "⏳ زندان نیم‌ساعته، پس بجنب! اگه زودتر آزاد بشه، این کار هم تمومه."
FREE_PRIZE = "🔓 جایزه: آزادی {}"
FREED = "🔓 {} رو فراری دادی! یکی بهت بدهکاره."
FREED_LATE = "🔓 تا تو برسی، {} خودش آزاد شده بود. ولی نیتت رو همه دیدن."

FIGHT_NAMES = {"fight": "👊 دعوا", "burglary": "🏠 دزدی از خونه", "con": "🎭 کلک", "prank": "🤡 شوخی خرکی"}
_LOSING = {"fight": "ببازی، می‌ری بیمارستان", "burglary": "ببازی، شاید بری زندان", "con": "ببازی، شاید بری زندان",
           "prank": "ببازی، فقط ضایع می‌شی"}
COMING = {"fight": "می‌خواد باهات دعوا کنه.", "burglary": "داره یواشکی از پنجره میاد تو خونه‌ت.",
           "con": "داره یه قصه‌ی عجیب برات تعریف می‌کنه و چشمش به کیف پولته.", "prank": "یه شوخی خرکی برات چیده."}
FACES = {"fight": {"stand": "🛡 وایمیستم جلوش", "run": "🏃 در می‌رم"},
         "burglary": {"stand": "🛡 تو تاریکی منتظرش می‌مونم", "run": "📣 داد می‌زنم"},
         "con": {"stand": "🛡 مچش رو می‌گیرم", "run": "🏃 می‌پیچونمش"},
         "prank": {"stand": "🛡 جوابش رو می‌دم", "run": "🏃 یواش جیم می‌شم"}}
_WAYS = {"stand": "{} حاضر و آماده منتظرت بود.", "run": "{} اهل درگیری نبود و خواست در بره.",
         "guard": "{} جواب نداد؛ با نگهبانش طرفی."}
_SHOUT = "{} داد زد که همه بیدار بشن."
_PARTS = {"weak": "ضعفش", "written": "نقشه‌ی نوشته‌شده", "awake": "آماده بودن", "start": "جلو افتادن"}


def _brought(points):
    """What gives a side its points."""
    parts = [f"{name} {fa(level)}" if what == "skill" else name or _PARTS[what] for what, name, level in points.parts]
    return "، ".join(parts) or "دست خالی"


def _loot(kind, coins):
    return min(MOST_COINS, int(coins * FIGHTS[kind]["share"]))


def fight_button(kind, points):
    return f"{FIGHT_NAMES[kind]} ({fa(points.total)} امتیاز)"


def fight_menu(target, offers, weak, away):
    """What this player can do to another one; `offers` are pairs of a kind and the own points."""
    name = target["nickname"]
    lines = [f"⚔️ {name}: چی‌کارش کنیم؟ ({fa(FIGHT_COST)} انرژی)"]
    for kind, points in offers:
        lines.append(f"\n{FIGHT_NAMES[kind]}: تا {fa(_loot(kind, target['coins']))} سکه. {_LOSING[kind]}.\n"
                     f"     ↳ داری: {_brought(points)}")
    if weak:
        lines.append(f"\n😳 ضعفش رو می‌دونی: {name} {weak}. {fa(WEAK)} امتیاز بیشتر داری.")
    else:
        lines.append(f"\n🔍 اگه ضعفش رو پیدا کنی ({fa(STUDY_COST)} انرژی، شانسی)، {fa(WEAK)} امتیاز بیشتر می‌گیری.")
    lines.append(f"\nهر امتیاز، شانست رو {fa(STEP)}٪ جابه‌جا می‌کنه. " + (
        "الان خونه نیست، پس فقط با نگهبانش طرفی." if away else
        f"{fa(ANSWER_SECONDS // 60)} دقیقه وقت داره جواب بده.\n"
        f"✍️ خودت بنویسی، {fa(WRITTEN)} امتیاز بیشتر می‌گیری. مثلاً: «سر کوچه جلوی #{name} رو می‌گیرم»"))
    return "\n".join(lines)


def study_rolling(odds):
    return f"🔍 داری از در و همسایه درباره‌ی {odds.about} پرس‌وجو می‌کنی. شانست {fa(odds.chance)}٪ شد.\n{throw(odds.need)}"


def studied(name, result):
    if result.success:
        return f"🤫 فهمیدی! {name} {result.story}."
    return f"{dice_line(result)}\nچیزی دستگیرت نشد." + (f"\n{JAILED}" if result.penalty else "")


def struck(name, waits):
    if waits:
        return (f"⚔️ رفتی سراغ {name}. حداکثر {fa(ANSWER_SECONDS // 60)} دقیقه وقت داره جواب بده. "
                "تاس بعدش می‌افته و خودم خبرت می‌کنم.")
    return f"⚔️ رفتی سراغ {name}. خودش نیست که جواب بده."


def fight_alarm(name, kind, sides):
    """Somebody comes; `sides` are the points for standing in the way and for running."""
    run = FACES[kind]["run"].split(maxsplit=1)[1]
    return (f"🚨 {name} اومده سراغت! {COMING[kind]}\n{fa(ANSWER_SECONDS // 60)} دقیقه وقت داری.\n\n"
            f"🛡 وایسی: {fa(sides['stand'].total)} امتیاز ({_brought(sides['stand'])}). ببری، حسابش رو می‌رسی.\n"
            f"🏃 «{run}»: {fa(sides['run'].total)} امتیاز ({_brought(sides['run'])}). ببری، پولت می‌مونه ولی اون هم سالم می‌ره.\n"
            f"✍️ یا همین‌جا بنویس چطور جلوش وایمیستی؛ {fa(WRITTEN)} امتیاز بیشتر داره.")


def fight_rolling(name, kind, way, weighed):
    what = _SHOUT if (kind, way) == ("burglary", "run") else _WAYS[way]
    return (f"{what.format(name)}\n💪 تو: {fa(weighed.attack.total)} امتیاز ({_brought(weighed.attack)})\n"
            f"🆚 {name}: {fa(weighed.defence.total)} امتیاز\nشانست {fa(weighed.odds.chance)}٪ شد.\n{throw(weighed.odds.need)}")


def fight_result(result):
    """The end of an attack, for the attacker."""
    lines = [dice_line(result), "", ("✅ " if result.success else "❌ ") + result.story, ""]
    if result.success:
        lines.append(coins_line(result.delta, result.bounty, result.links, chain_bonus(result.links))
                     if result.delta or result.bounty else "ولی جیبش خالی بود!")
        if result.weak:
            lines.append("😳 ضعفش به کارت اومد. دیگه همون رو تکرار نمی‌کنه.")
    elif result.penalty:
        lines.append(JAILED if result.penalty == "jail" else HOSPITAL)
    else:
        lines.append("دست خالی، ولی سالم برگشتی.")
    return "\n".join(lines)


def attacked(name, result, weak, odds):
    """The end of an attack, for the other one. `weak` is their new weakness, if the old one was
    used, and `odds` what it takes to run after the attacker."""
    if not result.success:
        start = f"🛡 نگهبانت جلوی {name} رو گرفت!" if result.way == "guard" else f"🎉 از پس {name} براومدی!"
        end = {"jail": f"🚔 {name} رفت زندان.", "hospital": f"🏥 {name} رفت بیمارستان."}.get(result.penalty, "پولت سر جاشه.")
        return f"{start}\n\n{result.story}\n\n{end}"
    lines = [f"🚨 {name} کارش رو کرد!", "", *([result.missed] if result.missed else []), result.story, "",
             f"−{fa(result.delta)} سکه" if result.delta else "ولی چیزی نداشتی که ببره."]
    if weak:
        lines.append(f"😳 ضعفت رو پیدا کرده بود. از حالا ضعفت اینه: {weak}.")
    if odds:
        lines.append(f"\n🏃 هنوز دور نشده! {fa(ANSWER_SECONDS // 60)} دقیقه وقت داری بری دنبالش "
                     f"({fa(odds.chance)}٪). بگیریش، پولت برمی‌گرده.")
    return "\n".join(lines)


def pursuit_rolling(name, odds):
    return f"🏃 دویدی دنبال {name}! شانست {fa(odds.chance)}٪ شد.\n{throw(odds.need)}"


def pursued(name, result):
    """The end of a pursuit, for the one who ran after the attacker."""
    end = f"💰 +{fa(result.delta)} سکه برگشت و {name} رفت بیمارستان." if result.success else "پولت رفت که رفت."
    return f"{dice_line(result)}\n\n{'✅' if result.success else '❌'} {result.story}\n\n{end}"


def hunted(name, result):
    """The same, for the attacker."""
    if result.success:
        return f"🚨 {name} اومد دنبالت!\n\n{result.story}\n\n−{fa(result.delta)} سکه\n{HOSPITAL}"
    return f"🏃 {name} اومد دنبالت، ولی بهت نرسید.\n\n{result.story}"


def watch(names, some, quiet):
    """The standing guard; `some` says whether the player has any tool to give."""
    return "\n".join((
        f"🛡 نگهبانت: {' و '.join(names) or 'دست خالی'}",
        "وقتی یکی بیاد سراغت و جواب ندی، نگهبانت با مهارت‌های خودت جلوش وایمیسته. "
        + (f"حداکثر {fa(ARMS)} تا وسیله هم بهش بده؛ خرج نمی‌شن." if some else "وسیله که پیدا کنی، می‌تونی به اون هم بدی."),
        "", "🔕 الان مزاحمت نمی‌شیم: نه موقع حمله ازت می‌پرسیم، نه وقتی به محل کارت می‌زنن." if quiet else
        "🔔 وقتی یکی بیاد سراغت، اول از خودت می‌پرسیم."))


def post_button(name, picked):
    return f"{'✅' if picked else '▫️'} {name}"


def you_are_free(name):
    return f"🔓 {name} زد به دل بازداشتگاه و درت آورد! آزادی. یکی بهش بدهکاری."


# ---- the plan of the day

BUTTON_BOAST = "📤 بفرست برای رفیقات"
BUTTON_UNDO = "↩️ از اول بچینم"
BUTTON_CRACK = "✅ همین نقشه‌ست"
DAILY_NO_MODEL = "داور الان جواب نمی‌ده. تلاشت نسوخت؛ با دکمه‌ها بچین یا چند دقیقه بعد دوباره بنویس."
DAILY_REJECTED = "داور این متن رو قبول نکرد، چون با قانون‌های شهر جور نیست. تلاشت نسوخت."
DAILY_NOTHING = ("تو این متن هیچ‌کدوم از مانع‌های نقشه‌ی روز حل نشد، پس حسابش نکردم. "
                 "بگو جلوی هر مانع از کدوم وسیله استفاده می‌کنی. اگه منظورت یه کار دیگه بود، اول «🎲 بریم خلاف» رو بزن.")
DAILY_LOST = "این بار نشد. جوابش این بود:"
_THING = {"tool": "🔧", "helper": "🧑", "skill": "💪"}
_SQUARE = {"g": "🟩", "y": "🟨", "r": "🟥"}


def kit_button(thing):
    return f"{_THING[thing['type']]} {thing['name']}"


def _daily_head(case):
    return f"🧩 نقشه‌ی روز، شماره‌ی {fa(case.number)}\n«{case.title}»\n{case.line}"


def _daily_try(found):
    """The last try, obstacle by obstacle."""
    last, lines = found.tries[-1], []
    for (name, _), mark, thing in zip(found.case.obstacles, last["marks"], last["picks"]):
        used = found.case.kit[thing]["name"] if thing is not None else None
        if mark == "g":
            what = used
        elif mark == "y":
            what = f"{used} به درد می‌خوره، ولی یه جای دیگه" if used else "فکرت خوبه، ولی تنهایی کافی نیست"
        else:
            what = f"{used} این‌جا به کار نمیاد" if used else "براش چیزی نداشتی"
        lines.append(f"{_SQUARE[mark]} {name}: {what}")
    return "\n".join(lines)


def daily_board(found):
    case, tried = found.case, len(found.tries)
    lines = [_daily_head(case), ""]
    if tried:
        lines += [f"تلاش قبلیت:\n{_daily_try(found)}", ""]
    else:
        lines += ["امروز کل شهر سر همین نقشه‌ست و وسیله‌ها برای همه یکیه. هر وسیله فقط یه بار به کار میاد.", ""]
    for number, ((name, _), thing) in enumerate(zip(case.obstacles, found.draft), 1):
        lines.append(f"{fa(number)}. {name} ← {case.kit[thing]['name'] if thing is not None else '؟'}")
    lines += ["", f"تلاش {fa(tried + 1)} از {fa(len(daily.COINS))}. اگه این بار بگیره: {fa(daily.COINS[tried])} سکه"]
    if None in found.draft:
        name = case.obstacles[found.draft.index(None)][0]
        free = "، ".join(thing["name"] for i, thing in enumerate(case.kit) if i not in found.draft)
        lines += [f"🎒 {free}", "", f"👇 برای «{name}» کدوم؟ یا کل نقشه‌ت رو تو یه پیام بنویس؛ شاید داور یه راه تازه رو هم قبول کنه."]
    return "\n".join(lines)


def daily_end(found, crowd, streak, rank, answer):
    """A puzzle that is over for this player."""
    tried, solved = crowd
    lines = [_daily_head(found.case), "", daily.grid(found), ""]
    if found.solved:
        lines.append(f"✅ با {fa(len(found.tries))} تلاش حلش کردی! +{fa(found.coins)} سکه")
        lines.append(f"نفر {fa(rank)} شهر شدی." if rank > 1 else "اولین نفر شهر بودی!")
        if streak > 1:
            lines.append(f"🔥 {fa(streak)} روز پشت سر هم")
    else:
        lines += [f"❌ {DAILY_LOST}", *_answer(found.case, answer)]
    lines += ["", f"تا الان {fa(solved)} نفر از {fa(tried)} نفر تونستن. نقشه‌ی بعدی ساعت سه‌ونیم شب میاد."]
    return "\n".join(lines)


def _answer(case, answer):
    return [f"• {name}: {case.kit[thing]['name']}" for (name, _), thing in zip(case.obstacles, answer)]


def daily_card(found, streak):
    """What a player sends to friends: how it went, but nothing of the answer."""
    lines = [f"🧩 نقشه‌ی روز هرگومش، شماره‌ی {fa(found.case.number)}", f"«{found.case.title}»", daily.grid(found),
             f"با {fa(len(found.tries))} تلاش" if found.solved else "من که نتونستم!"]
    if streak > 1:
        lines.append(f"🔥 {fa(streak)} روز پشت سر هم")
    return "\n".join((*lines, "تو می‌تونی؟"))


def daily_boast(nickname, found):
    how = f"با {fa(len(found.tries))} تلاش حلش کرد" if found.solved else "سه بار زد و نتونست"
    return f"🧩 نقشه‌ی روز، شماره‌ی {fa(found.case.number)}: «{found.case.title}»\n{nickname} {how}.\n{daily.grid(found)}\nکی بهتر می‌زنه؟"


def daily_link(bot):
    return f"https://t.me/{bot}?start=daily"


def share_url(bot, card):
    return f"https://t.me/share/url?url={quote(daily_link(bot), safe='')}&text={quote(card, safe='')}"


# ---- the night newspaper

BUTTON_PAPER = "📰 روزنامه"
BUTTON_DELIVERY = {True: "🔕 دیگه شب‌ها نفرست", False: "🔔 هر شب برام بفرست"}
DELIVERY = {True: "از امشب هر شب ساعت ۹ میاد.", False: "باشه، دیگه خودم نمی‌فرستم. هر وقت خواستی «روزنامه» رو بنویس."}
PAPER_NONE = "📰 هنوز روزنامه‌ای چاپ نشده. هر شب ساعت ۹ درمیاد، اگه شهر خبری داشته باشه."
PAPER_CITY = "🏚 شهر یادشه"
PAPER_WANTED = "🎯 تحت تعقیب"
PAPER_CASES = "🕵️ کار کی بود؟"


def _paper_change(change):
    line = f"• {change['title']} ({change['hood']})"
    if change["person"]:
        return f"{line}: {change['old_person']} اخراج شد و {change['person']} جاش اومد."
    if change["added"]:
        return f"{line}: یه مانع تازه گذاشتن، {change['added']}."
    return f"{line}: حواسشون جمع شده و راه قبلی دیگه جواب نمی‌ده." if change["closed"] else f"{line}: دوباره زدنش."


def _paper_case(case):
    line = f"• {case['title']} ({case['hood']})"
    return {"open": f"{line}: پرونده‌ش هنوز بازه.", "away": f"{line}: هیچ‌کس نفهمید کار کی بود.",
            "known": f"{line}: کار {case['name']} بود!"}[case["state"]]


def _paper_daily(today):
    case = daily.case(today["day"])
    if today["tried"]:
        lines = [f"«{case.title}»: {fa(today['solved'])} نفر از {fa(today['tried'])} نفر تونستن."]
        if today["hood"]:
            lines.append(f"زرنگ‌ترین محله: {today['hood']}")
    else:
        lines = [f"«{case.title}» هنوز هیچ‌کس رو ندیده. اولین نفر باش!"]
    lines.append("تا ساعت سه‌ونیم شب وقت داری.")
    if today["before"]:
        old = daily.case(today["day"] - 1)
        answer = "، ".join(old.kit[thing]["name"] for thing in daily.solution(old))
        lines.append(f"جواب دیروز، به ترتیب مانع‌ها: {answer}")
    return "\n".join(lines)


def paper(number, stories, data):
    parts = [f"📰 روزنامه‌ی شب، شماره‌ی {fa(number)}", stories]
    if data["changes"]:
        parts.append("\n".join((PAPER_CITY, *map(_paper_change, data["changes"]))))
    if data["attacks"]:
        caught = f" {fa(data['caught'])} نفر هم وسط فرار گیر افتاد." if data["caught"] else ""
        parts.append(f"⚔️ دعوای روز\nامروز {fa(data['attacks'])} بار یکی رفت سراغ یکی دیگه.{caught}")
    if data.get("cases"):
        parts.append("\n".join((PAPER_CASES, *map(_paper_case, data["cases"]))))
    parts.append(f"{KEY_DAILY}\n{_paper_daily(data['daily'])}")
    if data["wanted"]:
        parts.append("\n".join((PAPER_WANTED, *(f"• {name}: {fa(coins)} سکه" for name, coins in data["wanted"]))))
    return "\n\n".join(part for part in parts if part)


# ---- who did it?

BUTTON_CASES = "🕵️ کار کی بود؟"
BUTTON_OWN = "😎 کار من بود!"
CASE_NONE = "🕵️ الان تو محله‌ت پرونده‌ی بازی نیست. وقتی یکی یه دزدی تمیز بکنه، همین‌جا پیداش می‌شه."
CASE_NAMED = "🕵️ یکی «{}» رو تمیز انجام داده و در رفته، و اسم تو هم بین چهار تا مظنونه! بیا ببین کار کی بوده."
CASE_OVER = "🕵️ پرونده‌ی «{}» بسته شد. نتیجه پایین‌تره."
ACCUSED = "👉 ثبت شد: به نظر تو کار {} بوده. حالا بقیه رو هم راضی کن!"
OWNED = "😎 گفتی کار خودت بوده. حالا همه می‌دونن!"


def _tehran(at):
    minutes = int((at + 12600) // 60) % 1440  # three and a half hours ahead of UTC
    return f"{fa(minutes // 60)}:{fa(f'{minutes % 60:02}')}"


def ask_button(name):
    return f"🔎 {name}"


def accuse_button(name):
    return f"👉 {name}"


def accused(count):
    return f"{fa(count)} نفر می‌گن کار اینه"


def case(data, hood, names, votes, ends_at):
    clues = "\n".join(f"{fa(i)}. {clue['clue']}." for i, clue in enumerate(data["clues"], 1))
    suspects = "\n".join(f"• {name}" + (f" ({accused(votes[i])})" if votes[i] else "") for i, name in enumerate(names))
    return (f"🕵️ کار کی بود؟\nیکی زد و در رفت: «{data['title']}»، {hood}، {fa(data['coins'])} سکه.\n\n"
            f"سرنخ‌ها:\n{clues}\n\nمظنون‌ها:\n{suspects}\n\n"
            "🔎 یواشکی ازش پرس‌وجو کن. فقط یه سؤال داری و جوابش رو فقط خودت می‌بینی.\n"
            "👉 بگو کار خودشه. فقط یه بار!\n"
            f"تا ساعت {_tehran(ends_at)} وقت هست. حرف بزنین؛ دزد هم بینتونه.")


def testimony(name, number, clue, fits, repeated=False):
    before = "یه سؤال داشتی و جوابش این بود:\n" if repeated else ""
    end = (f"✅ به سرنخ {fa(number)} می‌خوره. شاید خودشه!" if fits else
           f"❌ به سرنخ {fa(number)} نمی‌خوره، پس کار این نیست.")
    return f"{before}🔎 {name}: {clue['yes' if fits else 'no']}.\n{end}"


def case_opened(ends_at):
    return (f"🕵️ پرونده‌ش باز شد و اسمت بین چهار تا مظنونه. تا ساعت {_tehran(ends_at)} لو نرو! "
            "خودت هم می‌تونی به یکی دیگه تهمت بزنی.")


def case_end(result, thief, blamed, right):
    head = f"🕵️ «{result.title}»"
    if result.kind == "cancelled":
        return f"{head}: پرونده بی‌نتیجه بسته شد."
    if result.kind == "caught":
        paid = (f"\n💰 {fa(result.fine // len(right))} سکه از پولش رسید به هر کی درست گفته بود: {_some(right)}."
                if result.fine >= len(right) else "")
        return f"🚨 لو رفت! «{result.title}» کار {thief} بود.{paid}"
    if result.kind == "blamed":
        lines = [f"{head}: محله گفت کار {blamed} بوده، ولی نبود! شهر با {fa(SORRY)} سکه ازش عذرخواهی کرد."]
    elif result.votes:
        lines = [f"{head}: محله به توافق نرسید و دزد قسر در رفت."]
    else:
        lines = [f"{head}: هیچ‌کس هیچی نگفت و دزد با خیال راحت خوابید."]
    if result.right:
        lines.append(f"🤫 {fa(len(result.right))} نفر درست گفته بودن، ولی کسی حرفشون رو باور نکرد.")
    return "\n".join(lines)


def case_for_thief(result):
    if result.kind == "caught":
        return f"🚨 لو رفتی! محله فهمید «{result.title}» کار تو بوده و {fa(result.fine)} سکه ازت گرفتن."
    glory = f" {fa(result.glory)} سکه هم برای زرنگیت گرفتی." if result.glory else ""
    return f"😎 هیچ‌کس نفهمید «{result.title}» کار تو بوده!{glory}\nمی‌خوای همه بدونن، یا یه راز بمونه؟"


def owned_up(nickname, title, story):
    return f"😎 {nickname} خودش اومد گفت: «{title}» کار من بود!\n\n{story}"


def masked_story(title):
    return f"یکی زد و در رفت: «{title}». هنوز هیچ‌کس نمی‌دونه کار کی بوده."


# ---- the officer

MOODS = ("فعلاً کاری به کارت نداره.", "یه کم ازت دلخوره؛ فرار ازش سخت‌تره.", "از دستت کفریه؛ فرار ازش خیلی سخت‌تره.",
         "عکست رو زده به دیوار اتاقش؛ فرار ازش از همیشه سخت‌تره.")
# (what happened now, how the last meeting ended): what the officer says. {} is where they last met.
_OFFICER = {
    ("jail", None): ("پس تو بودی! اسمم رو یادت بمونه، چون من اسمت رو نوشتم.",),
    ("jail", "won"): ("{} از دستم در رفتی. این بار نه.", "کفشم {} پاره شد. این بار کفش نو پوشیده بودم."),
    ("jail", "lost"): ("باز تو؟ {} گفتی بار آخرته.", "پتویی که {} بهت دادم هنوز تو همون سلوله. تا نکردیش."),
    ("caught", None): ("بد نمی‌دوی، ولی من هر روز صبح از همین کوچه می‌دوم.",),
    ("caught", "won"): ("{} پیچیدی دست چپ. این بار دست چپ وایساده بودم.", "{} که در رفتی، از فرداش هر روز می‌دوم."),
    ("caught", "lost"): ("{} هم همین‌جا گرفتمت. یه کوچه‌ی دیگه بلد نیستی؟", "{} من بردم، این بار هم من. بیا بشین."),
    ("away", None): ("یادداشت کردم: تند می‌دوه. دوباره می‌بینمت.",),
    ("away", "won"): ("باز هم؟ {} هم همین‌جوری پیچیدی تو کوچه!", "{} در رفتی، امروز هم در رفتی. دفتر من بسته نمی‌شه."),
    ("away", "lost"): ("{} گرفتمت، باز هم می‌گیرمت. فقط بذار نفسم جا بیاد.",),
    ("out", None): ("قفل رو عوض می‌کنم. تو رو هم یادم می‌مونه.",),
    ("out", "won"): ("{} از دستم در رفتی، حالا از زندان هم؟",),
    ("out", "lost"): ("تازه برات چایی ریخته بودم!", "کجا؟ {} هم حرفمون نصفه موند!"),
    ("exposed", None): ("می‌دونستم. فقط می‌خواستم محله خودش بگه.",),
    ("exposed", "won"): ("{} در رفتی، ولی محله لوت داد.",),
    ("exposed", "lost"): ("باز اسم تو اومد وسط. دفترم دیگه جا نداره.",),
    ("unsolved", None): ("پرونده بسته شد، ولی من یه صفحه براش نگه داشتم.",),
    ("unsolved", "won"): ("{} در رفتی، امروز هم کسی لوت نداد. یه روزی می‌شینیم حرف می‌زنیم.",),
    ("unsolved", "lost"): ("هیچ‌کس نفهمید. ولی من یادم نرفته {} کی رو گرفتم.",),
}


def officer_word(word):
    before = word["before"]
    lines = _OFFICER[word["kind"], before and ("won" if before["kind"] in ESCAPES else "lost")]
    where = f"سر «{before['place']}»" if before and before["place"] else "دفعه‌ی پیش"
    return f"👮 {word['name']}: «{lines[word['met'] % len(lines)].format(where)}»"


def officer_about(about):
    return f"👮 مأمورت {about['name']}: {fa(about['met'])} بار هم رو دیدین. {MOODS[about['heat']]}"


def officer_chase(about):
    if not about["met"]:
        return f"👮 {about['name']} دنبالته. هنوز نمی‌شناستت."
    if about["heat"]:
        return f"👮 باز هم {about['name']} دنبالته! {MOODS[about['heat']]}"
    return f"👮 باز هم {about['name']} دنبالته. قیافه‌ت رو خوب یادشه."


# ---- the dare

BUTTON_FLAG = "🏳 پرچم سفید"
BUTTON_REVENGE = "🥊 تلافی"
BUTTON_DARE_TOO = "🥊 من هم کُری می‌خونم"
BUTTON_DARE_SEND = "🥊 یه چت انتخاب کن"
BUTTON_CREW_WHY = "🧌 نوچه به چه کار میاد؟"
DARE_AGAIN = "تلافی"  # the word that opens the list for a revenge
DARE_FOR_RIVAL = "فقط برای حریف دست قبل"
DARE_OFF = "🥊 کُری هنوز روشن نشده. یه کم دیگه بیا."
DARE_NO_CHANNEL = "کُری مال گروه و چته، نه کانال"
DARE_GONE = "این کارت قدیمیه. یه کُری تازه بخون!"
DARE_WAYS = {"door": "در", "window": "پنجره", "roof": "پشت‌بوم"}
DARE_AT = {"door": "جلوی در", "window": "پشت پنجره", "roof": "روی پشت‌بوم"}
_DARE_ICONS = {"door": "🚪", "window": "🪟", "roof": "🏠"}
DARE_LINES = {
    "door": ("از در میام. زنگ هم می‌زنم که نگی خبر ندادی.", "از در میام. حال ندارم از دیوار برم بالا.",
             "از در میام، مثل آدم. کفشم رو هم درمیارم.", "از در میام. کلیدش زیر گلدونه، خودم دیدم."),
    "window": ("از پنجره میام. چفت نداره، خودم دیدم.", "از پنجره میام. پرده رو بزن کنار که راحت باشم.",
               "از پنجره میام. گلدون‌ها رو بردار که نشکنه.", "از پنجره میام. بازش بذار، هوا هم خوبه."),
    "roof": ("از پشت‌بوم میام. نردبونم رو هم آوردم.", "از پشت‌بوم میام. کولرت رو هم سر راه خاموش می‌کنم.",
             "از پشت‌بوم میام. رخت‌هات رو جمع کن که خیس نشه.", "از پشت‌بوم میام. گربه‌ی محل هم باهامه."),
}
DARE_NOBODY = "⌛ یه شبانه‌روز گذشت و هیچ‌کس جرئت نکرد جلوی {} وایسه."
DARE_NO_SHOW = "⌛ یه شبانه‌روز گذشت و حریف {} پیداش نشد."
DARE_FLAGGED = "🏳 {} پرچم سفید زد و این دعوا تموم شد."
DARE_GUARDED = {False: "🛡 نگهبانت رفت {}. تا یه دقیقه‌ی دیگه معلوم می‌شه!",
                True: "🛡 نگهبانت رفت {}. نیم دقیقه‌ی دیگه معلوم می‌شه!"}  # True: in the square
DARE_STILL = "🛡 نگهبانت {} وایساده و جاش عوض نمی‌شه. یه کم صبر کن!"
DARE_VOTED = {True: "رأیت ثبت شد: راست می‌گه", False: "رأیت ثبت شد: بلوفه"}
DARE_FLAG_UP = "🏳 پرچم سفیدت بالاست. حریفت دیگه نمی‌تونه برات تلافی بفرسته، مگه خودت دوباره شروع کنی."
DARE_YOUR_TURN = ("🥊 نوبت توئه! حریفت نگهبان رو درست گذاشته بود و گرفتت.\n"
                  "دکمه رو بزن، همون چت رو انتخاب کن و تلافی کن.")


def crew_link(username):
    return f"https://t.me/{username}?start=crew"


def _of_crew(count):
    """«one of the crew» or «4 of the crew», up to the half-space before the ending that says whose they are."""
    return f"{'یکی' if count == 1 else f'{fa(count)} تا'} از نوچه\u200c"


def dare_help(username):
    return ("🥊 کُری، سر نوچه\n"
            "یواشکی یه راه انتخاب می‌کنی: در، پنجره یا پشت‌بوم. بعد به رفیقت می‌گی از کجا میای؛ راست یا بلوف! "
            "اون هم با یه ضربه نگهبان می‌ذاره.\n"
            f"• رد بشی، {_of_crew(PASSED)}هاش میاد پیشت. گیر بیفتی، {_of_crew(CAUGHT)}هات می‌رن پیشش.\n"
            f"• هر شنبه هر کی کمتر از {fa(CREW_START)} تا داره، دوباره {fa(CREW_START)} تا داره. "
            f"از یه نفر روزی بیشتر از {fa(DARE_DAILY)} تا نمی‌شه گرفت.\n"
            "• تو گروه، بقیه رأی می‌دن که راست می‌گه یا بلوفه.\n\n"
            f"تو هر چتی بنویس @{username} و یه فاصله بزن تا لیستت باز بشه. لیست رو فقط خودت می‌بینی.")


def dare_name(name, somebody="یکی"):
    """A Telegram name keeps its own direction, so a Latin one does not turn the line around."""
    return f"\u2068{name or somebody}\u2069"


def dare_row(claim, real, targeted):
    """The title and the hint of a row in the list, which only the attacker sees."""
    hint = "✅ راستشه" if claim == real else f"🎭 بلوفه؛ از {DARE_WAYS[real]} میام"
    return f"می‌گم از {DARE_WAYS[claim]} میام", f"{hint} ({DARE_FOR_RIVAL})" if targeted else hint


def dare_guard_label(way):
    return f"{_DARE_ICONS[way]} {DARE_WAYS[way]}"


def dare_vote_label(honest, count):
    return ("✅ راست می‌گه" if honest else "🎭 بلوفه") + (f" ({fa(count)})" if count else "")


def _dare_tale(card, attacker, rival):
    """How the round went, for the card."""
    came, stood, honest = DARE_WAYS[card.real], DARE_AT[card.guard], card.claim == card.real
    if card.state == "caught":
        return (f"🛡 {rival} گرفتش!\n{attacker} از {came} اومد و صاف خورد به نگهبان. "
                + ("راستش رو گفته بود و حریف باور کرد." if honest else "بلوف زده بود، ولی دستش رو خوندن."))
    if honest:
        why = "راستش رو گفته بود و حریف باور نکرد!"
    elif card.guard == card.claim:
        why = "بلوفش گرفت!"
    else:
        why = "بلوفش لو رفت، ولی نگهبان جای اشتباهی بود."
    guard = rival if card.house else f"نگهبان {rival}"  # the night guard is one himself
    return f"💰 {attacker} رد شد!\n{guard} {stood} بود و {attacker} از {came} اومد. {why}"


def _dare_votes(card):
    honest, bluff = card.votes
    if not honest + bluff:
        return ""
    sides = [(f"{fa(count)} نفر {'گفت' if count == 1 else 'گفتن'} {word}" if count else f"هیچ‌کس نگفت {word}")
             for count, word in ((honest, "راست می‌گه"), (bluff, "بلوفه"))]
    line = f"🗳 {' و '.join(sides if honest else reversed(sides))}."
    if honest == bluff:
        return line
    return f"{line} " + ("حق با بیشتری‌ها بود." if (honest > bluff) == (card.claim == card.real) else "بیشتری‌ها گول خوردن!")


def _dare_crew(card, attacker, rival):
    """Who of the crew went where. The night guard has nobody: he only pays for the first win of a night."""
    if card.house:
        return f"🧌 اولین برد امشب {attacker} جلوی {SQUARE_HOUSE}: یه نوچه اومد پیشش.\n" if card.moved else ""
    caught = card.state == "caught"
    points = (CAUGHT if caught else PASSED) * card.stake
    winner, loser = (rival, attacker) if caught else (attacker, rival)
    if card.moved:
        won = f"🧌 {_of_crew(card.moved)}های {loser} {'رفت' if card.moved == 1 else 'رفتن'} پیش {winner}."
    elif card.crew[0 if caught else 1] == 0:
        won = f"🧌 {loser} دیگه نوچه‌ای نداشت که بره!"
    else:
        most = fa(SQUARE_DAILY if card.square else DARE_DAILY)
        won = f"🧌 از یه نفر روزی بیشتر از {most} تا نوچه نمی‌شه گرفت، پس فقط حساب دونفره {fa(points)} تا جلو رفت."
    return f"{won} الان {attacker} {fa(card.crew[0])} تا داره و {rival} {fa(card.crew[1])} تا.\n"


def _dare_score(card, attacker, rival):
    return f"📒 حساب دونفره: {attacker} {fa(card.score[0])}، {rival} {fa(card.score[1])}"


def dare(card):
    attacker, rival = dare_name(card.attacker), dare_name(card.rival, "حریف")
    if card.state == "expired":
        return (DARE_NO_SHOW if card.targeted else DARE_NOBODY).format(attacker)
    if card.state == "peace":
        return DARE_FLAGGED.format(dare_name(card.flagged))
    if card.state in ("passed", "caught"):
        parts = [_dare_tale(card, attacker, rival), _dare_votes(card),
                 f"{_dare_crew(card, attacker, rival)}{_dare_score(card, attacker, rival)}",
                 DARE_FLAGGED.format(dare_name(card.flagged)) if card.flagged is not None else ""]
        return "\n\n".join(part for part in parts if part)
    lines = [f"🥊 {attacker} چشمش به قلکته و کُری می‌خونه:\n«{DARE_LINES[card.claim][card.line % len(DARE_LINES[card.claim])]}»"]
    if card.past[0]:
        lines.append(f"📒 از {fa(card.past[0])} کُری قبلیش، {fa(card.past[1])} تا راست بوده.")
    if card.state == "guarded":
        lines.append(f"🛡 {rival} نگهبانش رو گذاشت! تا یه دقیقه‌ی دیگه معلوم می‌شه.")
    elif not card.targeted:
        lines.append("نگهبان رو کجا می‌ذاری؟ " + ("هرکی زودتر بزنه، حریفشه." if card.crowd else "راست می‌گه یا بلوفه؟"))
    elif card.rival:
        lines.append(f"این تلافیه و فقط {rival} می‌تونه نگهبان بذاره.\n{_dare_score(card, attacker, rival)}")
    else:
        lines.append("این تلافیه و فقط حریف دست قبل می‌تونه نگهبان بذاره.")
    if card.crowd:
        lines.append("بقیه رأی بدین: راست می‌گه یا بلوفه؟")
    return "\n\n".join(lines)


def dare_popup(card):
    """What the rival reads right after the round. Without names, because the journal keeps it."""
    if card.state == "caught":
        return f"🛡 گرفتیش! از {DARE_WAYS[card.real]} اومد و نگهبانت همون‌جا بود."
    return f"💸 از دستت در رفت! از {DARE_WAYS[card.real]} اومد و نگهبانت {DARE_AT[card.guard]} بود."


def dare_act(dare_id, act):
    """What somebody tapped, for the journal. Where the guard stands is a secret until the end."""
    what = {"f": "پرچم سفید", "v1": "رأی: راست می‌گه", "v0": "رأی: بلوفه"}.get(act, "نگهبان گذاشتن")
    return f"کُری {fa(dare_id)}، {what}"


DARE_SECRETS = {"p": "🤫 راهش رو انتخاب کرد.", "g": "🛡 جای نگهبانش رو شنید."}  # for the journal


def dare_note(card):
    """The card without names, for the journal."""
    votes = f"، رأی‌ها: راست {fa(card.votes[0])}، بلوف {fa(card.votes[1])}" if sum(card.votes) else ""
    if card.square:
        votes += f"، سر {fa(card.stake)}، تو میدون" + ("، جلوی نگهبان شب" if card.house else "")
    return {
        "picking": f"کارت کُری {fa(card.id)}: داره راهش رو انتخاب می‌کنه{votes}",
        "cancelled": f"کارت کُری {fa(card.id)}: پشیمون شد{votes}",
        "open": f"کارت کُری {fa(card.id)} بازه{votes}",
        "guarded": f"کارت کُری {fa(card.id)}: نگهبان گذاشته شد{votes}",
        "passed": f"کارت کُری {fa(card.id)}: مهاجم رد شد{votes}",
        "caught": f"کارت کُری {fa(card.id)}: مهاجم گیر افتاد{votes}",
        "peace": f"کارت کُری {fa(card.id)}: پرچم سفید",
        "expired": f"کارت کُری {fa(card.id)}: یه شبانه‌روز گذشت و کسی نگهبان نذاشت"}[card.state]


# ---- the square

DOORS = {True: "میدون باز شد", False: "میدون بسته شد"}
BUTTON_SQUARE_NEW = "🥊 یه کُری تازه"
BUTTON_SQUARE_COME = "🥊 بیا میدون"
BUTTON_SQUARE_CALL = "🔔 خبرم کن"
BUTTON_SQUARE_CALLS = {True: "🔕 دیگه خبرم نکن", False: "🔔 دوباره خبرم کن"}
SQUARE_CALLS = {True: "🔔 حله! هر شب ۲۱:۱۰، قبل از باز شدن میدون، خبرت می‌کنم. تا اون موقع، شهر مال توئه: «🎲 بریم خلاف» رو بزن.",
                False: "🔕 باشه، دیگه خبرت نمی‌کنم. میدون هر شب ۲۱:۱۵ بازه."}
SQUARE_SOON = "🥊 امشب میدون از ۲۱:۱۵ تا ۲۱:۴۵ بازه. بیا ببینیم کی قلکش سالم می‌مونه!"
SQUARE_HOUSE = "نگهبان شب"
SQUARE_CANCELLED = "لغو شد"
SQUARE_RULES = """🥊 این‌جا میدونه؛ جای کل‌کل کل شهر.

هر شب از ۲۱:۱۵ تا ۲۱:۴۵ بازه. بقیه‌ی روز این‌جا کسی نمی‌تونه بنویسه.

بنویس «کُری» یا «کُری ۲». عددش شرطه: ۱ تا ۳ نوچه. بعد یواشکی می‌گی از کجا میای، راست یا بلوف، و یکی باید بگیردت.

نوچه تو بات به درد می‌خوره: می‌ره جات زندان یا برات شناسایی می‌کنه.

حریف پیدا نشد؟ نگهبان شب می‌شینه.

دکمه رو بزن تا هر شب قبل از باز شدنش خبرت کنم."""
SQUARE_OPENED = """🥊 میدون بازه، تا ۲۱:۴۵!

بنویس «کُری ۲» یا دکمه رو بزن. کی جرئت داره؟"""
SQUARE_STUCK = "میدون باز یا بسته نمی‌شه. نگاه کن بات تو گروه ادمین باشه و اجازه‌ی محدود کردن اعضا رو داشته باشه."
SQUARE_LOST = "بات رو از میدون برداشتن. دوباره ادمینش کن، یا SQUARE_CHAT_ID رو تو .env خالی کن."
SQUARE_ALONE = "🌙 کسی ننشست، نگهبان شب جاش وایساد. (نگهبان شب رباته؛ فقط اولین برد هر شبت جلوش یه نوچه داره.)"


def square_moved(chat_id):
    return f"شماره‌ی گروه میدون عوض شد. تو .env بنویس SQUARE_CHAT_ID={chat_id} و بات رو از نو روشن کن."


def square_call_link(username):
    return f"https://t.me/{username}?start=square"


def square_night(night):
    lines = [f"🌙 میدون امشب: {fa(night.people)} نفر، {fa(night.rounds)} دست"
             + (f" که {fa(night.alone)} تاش جلوی {SQUARE_HOUSE} بود." if night.alone else ".")]
    lines.append(f"🎭 {fa(night.bluffs)} تا بلوف گرفت." if night.bluffs else "🎭 هیچ بلوفی نگرفت!")
    return "\n".join((*lines, "فردا شب ۲۱:۱۵، همین‌جا."))


def square_call(stake):
    """What somebody wrote, for the journal."""
    return f"کُری {fa(stake)}"


def square_secret(claim, real):
    """What the author hears after the choice. Nobody else sees it."""
    if claim == real:
        return f"🤫 می‌گی از {DARE_WAYS[claim]} میای و راست هم می‌گی. قیافه‌ت رو عادی نگه دار!"
    return f"🤫 می‌گی از {DARE_WAYS[claim]} میای، ولی از {DARE_WAYS[real]} میای. لو نده!"


def square_card(card):
    attacker = dare_name(card.attacker)
    rival = SQUARE_HOUSE if card.house else dare_name(card.rival, "حریف")
    if card.state == "cancelled":
        return f"🥊 {attacker} پشیمون شد و رفت."
    if card.state == "peace":
        return DARE_FLAGGED.format(dare_name(card.flagged))
    title = f"🥊 کُری سر {fa(card.stake)} نوچه"
    if card.state == "picking":
        return (f"{title}\n\n{attacker}، از کجا میای؟ راست می‌گی یا بلوف؟\n"
                "فقط خودت می‌فهمی کدوم رو زدی.")
    if card.state in ("passed", "caught"):
        parts = [title, SQUARE_ALONE if card.house else "", _dare_tale(card, attacker, rival), _dare_votes(card),
                 f"{_dare_crew(card, attacker, rival)}{_dare_score(card, attacker, rival)}",
                 DARE_FLAGGED.format(dare_name(card.flagged)) if card.flagged is not None else ""]
        return "\n\n".join(part for part in parts if part)
    lines = DARE_LINES[card.claim]
    seat = "جای تو" if not card.targeted and card.state == "open" else rival
    parts = [f"{title}\n{attacker}: «{lines[card.line % len(lines)]}»\nروبه‌روش: {seat}"]
    if card.past[0]:
        parts.append(f"📒 از {fa(card.past[0])} کُری قبلیش، {fa(card.past[1])} تا راست بوده.")
    if card.state == "guarded":
        parts.append(f"🛡 {rival} نگهبانش رو گذاشت! نیم دقیقه‌ی دیگه معلوم می‌شه.\nبقیه رأی بدین: راست می‌گه یا بلوفه؟")
        return "\n\n".join(parts)
    wins, pays = fa(PASSED * card.stake), fa(CAUGHT * card.stake)
    if card.targeted:
        parts.append(f"این تلافیه و فقط {rival} می‌تونه نگهبان بذاره.\n"
                     f"رد بشه، {attacker} {wins} تا نوچه می‌گیره. گیر بیفته، {rival} {pays} تا.")
    else:
        parts.append(f"رد بشه، {attacker} {wins} تا نوچه می‌گیره. بگیریش، تو {pays} تا.\nنگهبان رو کجا می‌ذاری؟")
    parts.append(f"تا {fa(SEAT)} ثانیه کسی ننشینه، 🌙 {SQUARE_HOUSE} می‌شینه؛ جلوی اون باخت چیزی کم نمی‌کنه و "
                 "فقط اولین برد هر شب یه نوچه داره.\nبقیه هم رأی بدین!")
    return "\n\n".join(parts)


def square_buttons(card):
    """Rows of (label, what it does, color)."""
    if card.state == "picking":
        return tuple(tuple((f"{icon} از {DARE_WAYS[way]}، {word}", f"p{2 * i + bluff}", None)
                           for bluff, icon, word in ((0, "✅", "راست"), (1, "🎭", "بلوف"))) for i, way in enumerate(WAYS))
    if card.state in ("open", "guarded"):
        votes = tuple((dare_vote_label(honest, count), f"v{int(honest)}", None)
                      for honest, count in zip((True, False), card.votes))
        if card.state == "guarded":
            return (votes,)
        return (tuple((dare_guard_label(way), f"g{i}", "primary") for i, way in enumerate(WAYS)), votes,
                (("✖️ لغو", "x", "danger"),))
    if card.state in ("passed", "caught") and not card.house and card.flagged is None:
        return ((BUTTON_REVENGE, "r", "success"),), ((BUTTON_FLAG, "f", None),)
    return (((BUTTON_SQUARE_NEW, f"n{card.stake}", "success"),),)


def square_act(dare_id, act):
    """What somebody tapped, for the journal."""
    what = {"n": "یه کُری تازه تو میدون", "r": "تلافی", "x": "لغو", "p": "انتخاب راه"}.get(act[0])
    if act[0] == "n":
        return what
    return f"کُری {fa(dare_id)}، {what}" if what else dare_act(dare_id, act)


# ---- the behavior report for the owner

BEHAVIOR_CAPTION = "📈 رفتار بازیکن‌ها"
BEHAVIOR_EMPTY = "تو این مدت هیچ بازیکنی کاری نکرده، پس فایلی نساختم."
BEHAVIOR_FAILED = "فایل گزارش نرسید. دلیلش تو لاگ برنامه‌ست؛ یه کم دیگه دوباره /behavior بزن."

# ---- what we know about a player, and leaving

BUTTON_LEAVE = "🗑 حذف حسابم"
BUTTON_LEAVE_YES = "🗑 آره، پاکش کن"
GHOST = "رفته #{}"  # no player can take a name with this mark
SOMEONE = "یکی که از شهر رفته"

PRIVACY = """🔐 چی ازت نگه می‌داریم؟

• شناسه‌ی عددی تلگرامت، که بدونیم تویی. شماره‌ت رو نداریم.
• لقبت، سکه‌هات، نوچه‌هات و کارهایی که تو بازی کردی.
• چیزهایی که برای بات می‌نویسی و دکمه‌هایی که می‌زنی، و این‌که کی صفحه‌ی شهر رو باز کردی و چی رو دیدی. مسئول بازی می‌تونه بخوندشون تا بازی رو درست کنه.

کی چی می‌بینه؟

• بقیه‌ی بازیکن‌ها لقبت، سکه‌هات و داستان کارهات رو می‌بینن. پس اسم واقعیت رو لقبت نکن.
• چیزهایی که می‌نویسی و می‌زنی، با لقبت، می‌ره برای یه هوش مصنوعی که داوری می‌کنه، داستان می‌گه و خلاصه‌ی بازی رو برای مسئولش می‌نویسه. اون سرویس مال ما نیست. شناسه‌ی تلگرامت براش نمی‌ره.
• اسم تلگرامت فقط روی کارت کُری میاد، اونم وقتی خودت بازی کنی. دو روز بعد از کارت، از پیش ما پاک می‌شه.
• حرف‌های گروه رو نگه نمی‌داریم؛ فقط دستورهایی که با / شروع می‌شن، و «کُری» تو میدون.

اینا تا وقتی حساب داری می‌مونن. هر وقت خواستی، حذفش کن:"""


def leave_ask(copies, banned):
    """`copies` is how many days the copies of the database are kept."""
    id_stays = ("• شناسه‌ی تلگرامت، چون دسترسیت بسته شده و حذف حساب بازش نمی‌کنه." if banned else
                f"• شناسه‌ی تلگرامت، فقط تا {fa(LEAVE_WAIT // DAY)} روز. تو این مدت نمی‌تونی از نو شروع کنی، "
                "تا کسی با حذف و شروع دوباره سکه جمع نکنه.")
    return f"""🗑 مطمئنی؟ این کار برگشت نداره.

پاک می‌شه: لقبت، سکه‌هات، نوچه‌هات، وسیله‌ها و مهارت‌هات، نقشت تو محله، داستان کارهات و هرچی برای بات نوشتی.

می‌مونه:
{id_stays}
• پیام‌هایی که قبلاً تو گروه‌ها رفته و بقیه هم توشون هستن.
• نسخه‌ی پشتیبان بازی، تا {fa(copies)} روز."""


GOODBYE = "👋 حسابت پاک شد. ممنون که همشهری ما بودی!"
BOUNTY_BACK = "👋 یکی که رو سرش جایزه گذاشته بودی از شهر رفت. {} سکه‌ت برگشت."


def gone(seconds):
    return f"👋 حسابت رو حذف کردی. {fa(max(1, math.ceil(seconds / DAY)))} روز دیگه می‌تونی از نو شروع کنی."
