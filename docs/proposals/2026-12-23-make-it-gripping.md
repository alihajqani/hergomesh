# Making Hergomesh gripping

A proposal for the owner. **Steps 1 and 2 of section 7 were built on 2026-12-23.** The
prompts in the code (`judge.py`, `referee.py`) are the ones that count; the drafts below are where they came from.
Evidence: the journals of 2026-12-21 and 22, the city database (8 players), the trial logs and the rules in the
code. Eight players are few: they show where people stumble, not how often.

## 1. The idea everything hangs on

**The player is the author. The game answers "yes, and...", and remembers.**

Any Telegram game can give coins for a tap. No other one can take "I bring Mamad the lock-picker, who wants ten
coins", make Mamad real, let him ruin the job, and bring him back a week later. So every change is judged by one
question: *does it give the player a story that they want to tell someone?*

## 2. What the evidence says

| # | Seen | Meaning |
|---|---|---|
| 1 | Two players wrote real plans. They wrote the longest texts, and one sent the same plan again and again while the model was down. Those who mostly tapped left early | Writing is the fun. Buttons are the way in, not the game |
| 2 | A lost job ended with "the captain must first check with the colonel". The player wrote: "this time I pay that colonel". The game answered: "not enough coins". They left the job | The story opened a door and the rules shut it |
| 3 | The same player brought "Mamad, for 10 coins". The game sold them "the old locksmith, for 200" | The player's own invention is thrown away |
| 4 | When a text leads to a purchase, `_offer` drops everything the model wrote. The player sees a price | The best jokes are paid for and never shown |
| 5 | The "hard" quick job pays about 52 coins per energy. A fully prepared job pays a median of 8 (tier 1), 34 (tier 2) and 44 (tier 3) | The rules reward the tap, not the plan |
| 6 | One player was jailed on the second step, failed to escape and stopped | Jail is a closed door, not an event |
| 7 | One player opened three jobs and dropped all of them; each look cost an energy | Curiosity is taxed |
| 8 | 7 group heists opened, 1 found three players, 5 found nobody | Playing together at the same minute fails in a small city |
| 9 | Solo jobs leave no trace in the group, and there was one shared story in total | The two halves of the game do not touch |
| 10 | The night newspaper nearly copied the stories it was given | It has facts but no job to do |

Row 5 is exact arithmetic on the ready scenes: cheapest full preparation, start level breath 1, gym work counted as
free, time in jail left out.

## 3. Strategies, in order

### A. Failing opens a door (first, and small)

After a lost job the game reveals something new about **the obstacle where the plan broke**.

- **Without the model:** one secret of that obstacle that the player has not found becomes known, free. If there is
  none, a hint.
- **With the model:** a few seconds after the loss a message arrives from someone in the city (prompt 5.4). It adds
  one new way past that obstacle, to **this job only**. That is how the colonel becomes real.
- Limits in code: only `secret` or `helper`, price class 1 or 2, two such doors per job, no coins.

### B. The player's words stay

- **Alias.** "Mamad" may be the locksmith to the rules, but the card, the bag and the story say Mamad.
- **Up to three moves in one text.** Players write three solutions at once. Read all, show them as a list with one
  button, "do all of it". Each still costs its energy and price.
- **Show the line** that the model wrote above every price.

### C. The heist is told beat by beat

Today one ending is written for the whole plan before anyone knows which obstacles the code will accept. Instead the
model writes **two short lines for each obstacle**, and the code builds the story:

```
🎬 شب بازی، ساعت دو...
✅ دیوار: قلاب رو انداخت و مثل گربه رفت بالا.
✅ ویترین: ممد تیزدست تا سه نشمرده بازش کرد.
⬛ هوادارها: ...
🎲 🎲   (۷ یا بیشتر)
💥 هوادارها: یکی‌شون داد زد «جام رو کجا می‌بری؟»
```

- Solved obstacles use `win`. The story breaks at the first unsolved one, or at the last one when all were solved.
- A win with an unsolved obstacle shows its `lose` line as the reason for the chase.
- The story can no longer contradict the ticks, and the dice fall at the exact moment that matters.

### D. One job a day for the whole city

Everyone gets the **same** scene each day, one try each. At 21:00 the newspaper prints the result. The player can
share a card that spoils nothing:

```
🏙 کار امروز شهر: الماس آبی
✅✅💡❌✅  🎲 ۹
نقشه‌ی من از ۸۱٪ شهر بهتر بود
```

26 scenes spread 8 players too thin; one scene gives them something to compare. It is also a reason to come back
that does not punish anyone who misses a day. The card needs no model.

### E. "Who did it?" joins the solo game to the group

A won job of 500 coins or more is posted in the group **without a name**: three clues and four suspects.

- **The code makes the puzzle.** Each player has public traits (two tools they own, their best skill). The clues are
  true facts of the job, picked so that only the thief fits all of them. City characters fill empty places.
  If no such clues exist, nothing is posted. The model only words the clues (prompt 5.6).
- One guess each, open until the newspaper. A right guess pays 50 coins from the city.
- If most guesses are wrong, the thief earns the title "ghost" for a day. Before posting, the thief may sign the
  job instead: fame, and no mystery.
- It works with four people who are never online together.

### F. A police officer who remembers you

At the first arrest a player gets **one** officer, with a name, a quirk and a memory. The code keeps the score and
one sentence about the last meeting, and gives them to the chase prompt. After three escapes in a row the officer
is replaced by a tougher one, and the newspaper reports it.

### G. Jail is a scene

A cellmate offers one secret for the open job, or training in strength. Both are allowed in jail, once per stay.

### H. Numbers that reward the plan

Looking at a job is free (opening costs 0 energy, not 1). Rewards:

| Coins per energy | tier 1 | tier 2 | tier 3 | tier 4 | tier 5 | quick 1 | quick 3 | quick 5 |
|---|---|---|---|---|---|---|---|---|
| Today | 8 | 34 | 44 | 77 | 177 | 21 | 52 | 50 |
| Proposed | 27 | 60 | 65 | 87 | 193 | 21 | 31 | 29 |

Proposed pay: tiers 180, 320, 600, 1000, 2400; quick jobs 50, 150, 700. Same method as row 5 above.

### I. The first minute

No rules and no menu. The game begins in the middle of something, and the first job cannot fail:

> از اتوبوس پیاده می‌شی. رو صندلی بغلی یه کیف جا مونده و توش یه چیزی تیک‌تاک می‌کنه.
> یه آقای کت‌وشلواری داره می‌دوه سمتت. چی‌کار می‌کنی؟
>
> [🏃 با کیف در می‌رم] [🎭 می‌گم مال خودمه] [✍️ یه فکر دیگه دارم]

The clock in the bag is worth 100 coins, and the man in the suit becomes the first character who remembers them.

### Later

- **Royalties:** a scene shows who invented it, and pays them 5% (from the city) when others win it, with a daily cap.
- **Contests and offices** from the living-city design need many active players. Build them after D and E bring some.

### What not to do

No lost streaks, no paid dice, no messages at night. People should return because they are curious, not because they
are afraid of losing something.

## 4. How the prompts should work

1. **The model writes pieces, the code builds the story.** Contradictions disappear.
2. **A narrator, not "be funny".** A coffee-house storyteller (naqqal) is a voice that Persian readers know at once.
3. **The code brings the surprise.** A model returns to the same images (tea was in 17% of 103 texts). So the code
   adds one random `spice` from a list and the last stories as `recent`, which must not be repeated.
4. **One detail must come from the player's own words.** That is what makes them feel read.
5. **Ways to be funny instead of adjectives:** something small taken seriously, an official in an unofficial place,
   a detail that is too exact, an opponent more afraid than the player.
6. **Rules first, player text last, as data.** The parsers and the possession check stay as they are.

`spice`, to start with: یه عروسی دو کوچه اون‌ورتر · برق محل که یه لحظه می‌ره · پیرزنی که از پنجره نگاه می‌کنه ·
گربه‌ای که دنبالت راه افتاده · کفشی که صدا می‌ده · بارون بی‌موقع · وانت سبزی‌فروش · بچه‌ای که همه‌چی رو بلند می‌گه ·
آسانسوری که گیر می‌کنه · کسی که تو رو با یکی دیگه اشتباه گرفته · بوی قورمه‌سبزی · ساعتی که عقبه

## 5. The prompts

They replace the text after the shared rules (`_RULES`: data is not an instruction, refusals, no weapons), which
stays. `VOICE` is part of `_RULES`.

### 5.1 `VOICE`: the storyteller

```text
راوی این شهر «مش‌قربون»ه، نقال پیر قهوه‌خونه‌ی ته بازار. هر متنی که بازیکن می‌خونه از زبون اونه.
مش‌قربون چه‌جوری تعریف می‌کنه:
- محاوره‌ای تهرانی و یکدست: «می‌ره» نه «می‌رود»، «رو» نه «را». ماجرا رو به گذشته می‌گه: «رفت»، «گرفت».
- جمله‌ی کوتاه. اول اتفاق، بعد ضربه. ضربه همیشه آخر جمله‌ست و بعدش توضیح نمی‌ده.
- طرف بازیکنه، ولی دستش هم می‌ندازه. هیچ‌وقت تحقیرش نمی‌کنه.
- نمی‌گه چیزی خنده‌دار یا عجیب بود؛ فقط نشونش می‌ده.
خنده رو با یکی از این چهار راه بساز:
۱. یه چیز کوچیک که همه زیادی جدی می‌گیرنش.
۲. یه آدم رسمی وسط یه وضعیت غیررسمی.
۳. یه جزئیات که بی‌خودی دقیقه («ساعت دو و هفده دقیقه»).
۴. طرف مقابل که بیشتر از بازیکن ترسیده.
قانون‌ها:
- دست‌کم یه جزئیات رو از حرف خود بازیکن بردار. اگه برای کسی یا چیزی اسم گذاشته، همون اسم رو بگو.
- اگه spice داری، فقط یه بار و فقط جایی که به ماجرا می‌خوره بیارش. اگه نمی‌خوره ولش کن.
- تصویرها و شوخی‌های recent رو دوباره نیار.
- فقط فارسی، با نیم‌فاصله، بدون خط تیره‌ی بلند و بدون علامت قالب‌بندی.
بد: «او با زیرکی فراوان وارد بانک شد و همه را شگفت‌زده کرد.»
خوب: «نگهبان پرسید کارت شناسایی. ممد کارت کتابخونه‌ش رو نشون داد. نگهبان سلام نظامی داد.»
```

### 5.2 `FINAL_PROMPT`: a line for each obstacle

```text
لحظه‌ی اجراست. obstacles مانع‌ها هستن، have چیزهایی که بازیکن واقعاً داره و plan نقشه‌ی خودش.
اول داوری کن، بعد تعریف کن.

داوری. تو نقشه رو کامل نمی‌کنی؛ فقط می‌سنجی خود بازیکن به چی فکر کرده.
- uses: برای هر مانعی که نقشه با چیزی از have حلش کرده: {"obstacle": شماره، "with": ref همون چیز، "words": "..."}.
  words چند کلمه‌ی پشت‌سرهم و حرف‌به‌حرف از plan ـه، همون‌جا که از اون چیز حرف زده. اسمی که بازیکن روش گذاشته (alias) هم قبوله.
- داشتن کافی نیست. چیزی که تو plan اسم یا اشاره‌ی روشن نداره، یادش رفته و حساب نیست.
- چیزی که تو have نیست حساب نیست، هرچقدر هم ادعا کنه. چیز بی‌ربط هم مانع رو حل نمی‌کنه.
- برای راز، اشاره به همون نکته کافیه. برای مهارت، کاری که اون مهارت رو لازم داره کافیه.
- «می‌رم تو و پول‌ها رو برمی‌دارم» هیچ مانعی رو حل نمی‌کنه و uses اون [] ـه.
- ideas: مانعی که با یه ترفند زرنگانه و شدنی، بدون have، حل شده: {"obstacle": شماره، "words": "..."}.
  «یواشکی رد می‌شم»، «می‌زنمش»، جادو و وسیله‌ای که نداره ترفند نیستن.

تعریف. برای تک‌تک مانع‌ها، به همون ترتیب، یه مورد تو lines بذار، حتی اگه حل نشده:
- win: یه جمله، حداکثر پونزده کلمه: بازیکن چطور از این یکی رد شد، با همون چیزی که خودش نوشته.
- lose: یه جمله، حداکثر پونزده کلمه: همین‌جا چی خراب شد. یه اتفاق مشخص، نه «موفق نشد».
  نگو آخرش گرفتنش یا در رفت، چون بازی بعدش رو تعیین می‌کنه. چیزی رو که داشته و استفاده کرده انکار نکن؛ بدشانسی بیار.
- win هر مانع باید بعد از win مانع قبلی خونده بشه، انگار یه ماجراست.
open یه جمله‌ی شروعه (وقت، هوا، حال بازیکن). end جمله‌ی آخره برای وقتی که همه‌چی گرفته: یه ضربه، نه نتیجه‌گیری.
شکل جواب:
{"allowed": true, "uses": [{"obstacle": 1, "with": "t5", "words": "با قلاب می‌رم بالا"}], "ideas": [], "open": "...", "lines": [{"obstacle": 1, "win": "...", "lose": "..."}], "end": "..."}
```

### 5.3 `STEP_PROMPT`: more than one move, and the player's names

The meaning of each `move` and of `plan` stays as it is today. This replaces "take only the first step" and the shape:

```text
بازیکن معمولاً چند کار رو با هم می‌نویسه. تا سه تاش رو به همون ترتیب تو moves بذار و چیزی رو جا ننداز.
هر مورد: {"move": "...", "obstacle": شماره یا null، "thing": {...} یا null، "alias": "..." یا null، "line": "...", "fail": "..."}
- alias: اگه بازیکن برای آدم یا وسیله اسم گذاشته («ممد تیزدست»)، همون اسم، حرف‌به‌حرف. thing.name نزدیک‌ترین چیز از things باشه، ولی تو line و fail فقط alias رو بگو.
- اگه چیزی که خواسته تو things نیست و معقوله، همون رو تازه بساز. به‌زور شبیهش رو نفروش.
- کسی که خودش مانعه (مثل سروان پشت میز) رو نمی‌شه استخدام کرد. خریدنش یعنی scout روی همون مانع: ببینه چی دلش رو نرم می‌کنه.
- line: یه جمله وقتی گرفت، fail: یه جمله وقتی نگرفت. برای scout نگو چی کشف شد. برای buy از قیمت حرف نزن، بازی خودش می‌گه.
reply فقط برای وقتیه که moves خالیه: جواب مستقیم به سؤالش، بعد یه قدم مشخص از market. حداکثر دو جمله.
اگه بازیکن به چیزی از last_story اشاره کرد، ادامه‌ی همونه؛ جدی بگیرش و هیچ‌وقت نگو «ولش کن».
شکل جواب:
{"allowed": true, "plan": false, "moves": [{"move": "buy", "obstacle": 2, "thing": {"type": "helper", "name": "پیرمرد قفل‌ساز", "cost": 2, "strong": false, "vehicle": false}, "alias": "ممد تیزدست", "line": "...", "fail": "..."}], "reply": ""}
```

### 5.4 `DOOR_PROMPT`: after a loss (new)

Facts: `player`, `scene`, `broke_at` (name and listed solutions of the obstacle), `last_story`, `plan`, `things`.

```text
کار بازیکن سر مانع broke_at خراب شد و last_story چیزیه که خونده. حالا یه نفر از همین شهر یه پیام کوتاه براش می‌فرسته که یه راه تازه جلوی پاش می‌ذاره.
- پیام باید از دل last_story دربیاد. اگه توش اسم کسی یا چیزی اومده که هنوز ازش استفاده نشده (یه سرهنگ، یه همسایه، یه کلید)، همون رو باز کن.
- from: فرستنده، با یه لقب بامزه. آدمیه که خودش هم یه نفعی داره.
- message: حداکثر دو جمله، از زبون خودش. راه رو نشون بده، ولی نگو حتماً جواب می‌ده.
- door: راه تازه، فقط برای همین مانع. یا {"type": "secret", "text": "یه ساعت، عادت یا ضعف مشخص"} یا {"type": "helper", "name": "...", "cost": 1 یا 2}.
- door نباید تکرار راه‌حل‌های broke_at باشه و نباید مانع رو خودبه‌خود حل کنه؛ بازیکن باید تو نقشه‌ی بعدی ازش استفاده کنه.
شکل جواب:
{"allowed": true, "from": "...", "message": "...", "door": {"type": "helper", "name": "سرهنگ بازنشسته", "cost": 2}}
```

### 5.5 `CHASE_PROMPT`: the officer who remembers

`officer` holds `name`, `quirk`, `escaped` and `caught` (counts), and `last` (one sentence or null).

```text
کار انجام شده ولی officer دنبال بازیکنه. story ماجرا تا اینجاست و escape راهیه که بازیکن نوشته.
officer یه آدمه، نه «پلیس»: با اسم و quirk خودش بیارش. اگه last داره، یه اشاره‌ی کوتاه بهش بکن؛ این دو تا همدیگه رو یادشونه.
- escaped بیشتر از caught یعنی قضیه براش شخصی شده. caught بیشتر یعنی از خودش مطمئنه.
- هیچ‌وقت خشن یا واقعاً ترسناک نیست؛ لجبازه.
idea فقط وقتی true ـه که راه بازیکن مشخص، زرنگانه و شدنی باشه و به جای واقعی شهر بخوره. «می‌دوم» زرنگانه نیست.
success_text یعنی در رفت، fail_text یعنی گرفتنش؛ هرکدوم حداکثر دو جمله و ادامه‌ی همون راه فرار.
remember: یه جمله که officer دفعه‌ی بعد از این دیدار یادش می‌مونه، جوری که با هر دو پایان جور باشه.
شکل جواب:
{"allowed": true, "idea": false, "success_text": "...", "fail_text": "...", "remember": "..."}
```

### 5.6 `CLUES_PROMPT`: who did it? (new)

The code picks the true facts and never sends the thief's name. It refuses an answer that contains a nickname.

```text
دیشب تو شهر یه کاری شده و هیچ‌کس نمی‌دونه کار کی بوده. scene خود کاره و traces ردهای واقعی.
- notice: خبر، حداکثر دو جمله، از زبون یه شاهد بامزه که خودش هم درست ندیده.
- clues: برای هر مورد traces دقیقاً یه سرنخ، به همون ترتیب، هرکدوم یه جمله. خود وسیله یا مهارت رو اسم نبر؛ اثرش رو بگو: به‌جای «طناب و قلاب»، «لب پشت‌بوم یه خراش تازه بود».
- سرنخ باید منصفانه باشه: کسی که جواب رو بدونه بگه «آها، معلوم بود».
- هیچ رد دیگه‌ای از خودت نساز و به کسی تهمت نزن.
شکل جواب:
{"allowed": true, "notice": "...", "clues": ["...", "...", "..."]}
```

### 5.7 `NEWSPAPER_TASK`: a paper, not a list

Facts: `stories`, `today` (the daily job: tries, wins, best plan), `open_case` or null, `numbers`.

```text
شماره‌ی امشب «هرج‌ومرج‌نامه» رو بنویس، روزنامه‌ای که خودش رو زیادی جدی می‌گیره. خبرها رو رونویسی نکن؛ مثل خبرنگاری بنویس که دیر رسیده و از همسایه‌ها پرسیده.
این بخش‌ها، هرکدوم یه یا دو خط و با ایموجی خودش:
📰 تیتر: بزرگ‌ترین ماجرای stories، انگار خبر جهانیه.
🗞 دو خبر دیگه، هرکدوم با یه نقل‌قول از یه شاهد بی‌اسم.
🏙 کار امروز شهر: از today، چند نفر رفتن و چند نفر بردن.
🔎 پرونده‌ی باز: فقط اگه open_case داری.
📌 نیازمندی‌ها: یه آگهی کوتاه که از خرابکاری یکی از همین خبرها دربیاد.
عدد و اسم فقط از داده‌ها. بخشی که داده نداره رو کلاً ننویس.
```

### 5.8 `GOAL_PROMPT`: three additions

```text
- صحنه باید یه سؤال داشته باشه که آدم بخواد جوابش رو ببینه. line همون سؤاله تو لباس خبر: «امشب آخرین شبه که کلید تو جیبشه.»
- who یه چیزی می‌خواد که به ماجرا ربط داره (می‌خواد تحسین بشه، می‌خواد زود بره خونه). ضعفش از همین خواسته درمیاد، نه از یه ترس بی‌ربط.
- دست‌کم یکی از مانع‌ها راهی داشته باشه که آدم با شنیدنش بخنده و بگه «این رو باید امتحان کنم».
```

## 6. How to know that they are better

1. **The old gate stays:** the careful plan must beat the lazy one in at least 9 of 10 scenes.
2. **Blind choice.** The same ten plans go through the old and the new prompt. The owner reads ten unnamed pairs and
   picks the better one. Eight of ten or more is a real difference; six is a coin toss.
3. **Code checks:** no contradiction with the ticks, a word of the player in the story, no image from `recent`.
4. **Time.** Five to six obstacles with two lines each make the answer longer. If the median grows by more than a
   third, `lines` is asked only for the first four obstacles.

That is about 20 requests for the pairs and 45 for the gate.

## 7. Order of building

| Step | What | Model work |
|---|---|---|
| 1 | A without the model, show the lost lines, aliases, free opening, rewards (H), jail (G) | small |
| 2 | Prompts 5.1 to 5.4: beats, several moves, doors | test first |
| 3 | The daily job and its card (D), the new newspaper, the first minute (I) | one prompt |
| 4 | "Who did it?" (E) and the officer (F) | two prompts |

After each step, look at three numbers: how many players write a second text, how many return the next day, and how
many stories are shared.
