# The crew («نوچه»): what a dare is really about

Status: approved by the owner on 2026-12-26, who also chose the sign 🧌; built the same day, not played yet. It
replaces honor («آبرو») on every dare, in the square and in other chats.

## Why

The owner looked at the cards and said: honor is not an attractive word, and what somebody wins has to be useful, because
nobody cares whether a useless thing goes up or down. Honor buys nothing today. That was also the open question at the end
of the [design of the square](2026-12-26-square-design.md).

- **Goal:** a player can say in one sentence what a won round is good for.
- **Goal:** losing hurts, but nobody is shut out of the game by it.
- **Goal:** a duel in a group brings people into the city, because the crew works only there.
- **Never:** a crew for coins or for money, in either direction; a use that decides whether a robbery succeeds.
- **Not now:** a third use, sending a crew to other players, the title «گنده‌ی میدون», a screen of the crew in the web app.

## What people see

A **نوچه** is a small-time helper. Everybody has some, and people bet them:

```
🥊 کُری سر ۲ نوچه
نیما: «از پشت‌بوم میام!»
روبه‌روش: جای تو
رد بشه، نیما ۲ تا نوچه می‌گیره. بگیریش، تو ۴ تا.
```
```
🛡 سارا گرفتش!
نیما از پنجره اومد و صاف خورد به نگهبان. بلوف زده بود، ولی دستش رو خوندن.

🧌 ۴ تا از نوچه‌های نیما رفتن پیش سارا. الان نیما ۶ تا داره و سارا ۱۴ تا.
📒 حساب دونفره: نیما ۰، سارا ۴

[ 🥊 تلافی ]
[ 🏳 پرچم سفید ]
[ 🧌 نوچه‌هام به چه دردی می‌خورن؟ ]
```

The last button is a link to the private chat with the bot. It is under every finished card, also for people who are not
players of the city yet: their crew is already there when they come.

### What a crew does

One نوچه does one job and is gone. In private chat only:

| Job | Where the button is | What happens | Without it |
|---|---|---|---|
| **می‌ره جات زندان** | under every message about being in jail | the player is free at once | 30 minutes; one try with the dice, which adds 10 minutes when it fails; or 200 coins from somebody else |
| **می‌ره شناسایی** | on the card of a job | it surely finds the next thing: an obstacle, a secret or a hint | 1 energy (half an hour) and a roll that fails about three times in ten |

- **At most three jobs a day.** The day starts at 03:30, as everywhere in the game.
- `/me` shows «🧌 نوچه: ۱۲». The button there and the link under the cards open one screen: how many there are, how many
  jobs are left today, both jobs, and how to win more.
- The buttons are there only when the job can be done now; from jail or hospital nobody can send a scout, as today. Somebody without a نوچه, or after three jobs, does not see
  them; the screen of the crew says why.

### Getting and losing them

| | Now (honor) | New (crew) |
|---|---|---|
| Start | 10 every Saturday, whatever was left | **everybody with fewer than 10 has 10 again on Saturday; who has more keeps them** |
| A round against a person | stake to the attacker, twice the stake to the guard | the same |
| From one person in a day | 3, in the square 6 | the same |
| Highest stake | half of what the player has | the same; «کُری ۱» is always possible |
| Against the night guard | nothing | **the first win of each night brings one نوچه; a loss costs nothing** |

Why the two changes: useful things that vanish on Saturday would feel like theft, and an evening alone has to be worth
something too, since nobody is promised for the first nights.

## How it is built

**Chosen: the count that exists, with a use.** The rules of honor are written, tested and reviewed: caps, two people who
answer at once, leaving, scores. Only the word, the Saturday rule and the night guard change; the jobs are new.

- `game/dares.py`: `honor()` becomes `crew()`, with `max(10, what is left)` in a new week. The column in the database keeps
  its name, because the server must be able to go back to the version before.
- `game/crew.py` (new): how many there are, how many jobs are left today, `free(player)` and `look(player)`. `look` uses
  `operations.overhear`, which exists: what a scout would find next, without dice.
- `store.py`: a table `crew_jobs(id, player_id, kind, at)`. It counts the three jobs of a day and feeds `/stats`. No table
  that exists is changed.
- `bot/crew.py` (new): the screen, the link `?start=crew`, the two buttons. `bot/controller.py` and `bot/screens.py` add them
  to the messages about jail and to the card of a job.
- `bot/texts.py`: every «آبرو» of the dares goes, also in the help and in the message that the owner pins.
- `game/leave.py`: the jobs are deleted with the account, and the count becomes 0 as today.

In the web app messages show with their buttons. Only the card of a job is drawn by the page itself, so the button of
the scout is there too.

**Not chosen.**
- *Energy or coins as the stake:* energy means nothing to somebody who is not a player yet; coins look like gambling, and a
  second account moves them easily.
- *A price for each job (jail 3, scouting 1):* one job for one نوچه needs no explanation. If everybody only buys their
  way out of jail, a price is the first thing to change.
- *A crew that helps by being there, with better odds:* it makes winners stronger in everything, nobody decides anything, and
  two dice move in big steps.

## Second accounts

Nothing stops somebody from beating their own second account. What it brings is small: at most six a day in the square
from each account, and **only three jobs a day, however many there are**: about an hour and a half of waiting saved. The limit does not need
to know who cheats. Deleting an account and coming back takes a week, so it is no way to get a new crew.

## When something breaks

| What happens | What is left | What people see |
|---|---|---|
| A job is tapped twice | the first counts, one نوچه is gone | the second says that the player is free, or that it is done |
| There is nothing left to find | no نوچه is gone | «هرچی بود رو فهمیدی. وقتشه دست به کار بشی.» |
| The bot stops in the middle | the نوچه and what it did are saved together, or neither | the next message shows the state |
| The message about it does not arrive | the job is done | `/me` and the card of the job show it |
| A crew is used while a card is open | the loser pays what is left, never below 0 | the card says how many really went |
| Fewer than 10 on the day of the change | the old count stays until Saturday | the new word, the same number |
| Somebody without any نوچه plays | «کُری ۱» works; they can win, and a loss takes nothing | «بازنده دیگه نوچه‌ای نداشت که بره!» |
| No model | nothing: the crew does not use one | no difference |

## How we know that it works

`/stats` gets a line for seven days: jobs by kind, and how many people of finished cards used at least one.

- **Good:** after two weeks, a third of the players who finished a round used a نوچه at least once.
- **Bad:** if fewer than one in ten did, the jobs are not worth it, and a better job comes before any new rule.

Both numbers are guesses of 2026-12-26.

## Calls made here, for the owner to check

1. One نوچه for one job, also for jail.
2. Three jobs a day.
3. More than 10 stay on Saturday.
4. The first win of a night against the night guard brings one.
5. The link to the crew is under every finished card, also in chats of other people.
6. The sign is 🧌.

## Not known yet

- Whether three jobs a day are few enough to protect the game and enough to be wanted.
- Whether a free way out of jail makes jail too light. It is at most three times a day, and each one is a stake less.
