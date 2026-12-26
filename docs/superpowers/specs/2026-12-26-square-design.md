# The square («میدون»): one group for the whole city, open half an hour a night

Status: approved by the owner on 2026-12-26, not built yet. The direction: a nightly group,
cards with an empty seat, and a night guard who takes the seat when nobody does.

**Changed later:** the stake is no longer honor but the crew, and the first win of a night against the night guard counts.
See [the crew](2026-12-26-crew-design.md), which waits for approval.

## Why

The owner saw a group of 83,000 people where two words start a duel and the result is public. Hergomesh has the
duel (the dare) but no place where players of the whole city meet. **Nobody is promised for the first night**, so the
square has to be worth opening for one person, and must never look deserted.

- **Goal:** somebody who writes «کُری ۲» has a result within about two minutes, whoever else is there.
- **Goal:** we can count whether people come back, before the link becomes public.
- **Not now:** heists and courts for the city center, the throne, neighborhood against neighborhood, pictures with
  the names or photos of players, automatic moderation. They come after the gate below.
- **Never:** stakes in coins, honor for money, players who are secretly bots, mass messages in groups of others.

## What people see

The chat is open from 21:15 to 21:45 in Tehran, right after the newspaper. For the rest of the day nobody can write.
The newspaper and a pinned message are there; the pinned one says when the square opens and has the button
«🔔 خبرم کن», a link to the private chat with the bot. So whoever comes at noon can play the city meanwhile.

1. **Somebody writes «کُری» or «کُری ۲».** The number is the stake, 1 to 3; without a number it is 1.
2. **The bot answers with one card**, with six buttons only for this person: door, window or roof, each as «راست»
   or «بلوف». A bluff takes one of the other two ways at random. The tap is private, so one tap sets the claim and
   the truth.
3. **The same card gets its empty seat:**

   ```
   🥊 کُری سر ۲ آبرو
   نیما: «از پشت‌بوم میام!»
   روبه‌روش: جای تو
   رد بشه، نیما ۲ تا می‌گیره. بگیریش، تو ۴ تا.

   [ در ]  [ پنجره ]  [ پشت‌بوم ]
   [ لغو ]
   ```

4. **A rival sits down by placing the guard.** The others have 30 seconds to vote: true or bluff.
5. **The result replaces the card:** both names, what was true, the honor of both, their score, and the buttons
   «تلافی» and «پرچم سفید». «تلافی» posts a new card that only the rival may answer.

**The night guard.** After 90 seconds without a rival he takes the seat, also on a revenge, and the result comes at
once. The card says that he is a bot. No honor moves, but the score against him is kept («نگهبان شب ۷، نیما ۵»).
He remembers the last ten rounds of this player in the square. With `t` true claims in `n` rounds he believes the claim
with probability `(t+1)/(n+2)`, and otherwise picks one of the other two ways. So a habit gets punished, and somebody
who mixes well gets through two times in three.

When the chat opens, one message says how to play and has a button for a first card. At the end the chat closes, open cards finish, and one message sums up the night in numbers, without names. A night without a round gets none.

## Rules

- The attacker wins the stake, a right guard twice the stake: the same 1 to 2 as the dare today, so it stays fair.
- Nobody opens a card with a stake of which they could not pay the double. A stake of 1 is always allowed. A loser
  pays at most what they have.
- One person takes at most 6 a day from the same person in the square. It is 3 in other chats.
- One open card per person, and four in the square. A cancel is for the author, until somebody sits down.
- Cards show the Telegram first name of people who wrote or tapped themselves, never the nickname. Otherwise the
  group would learn who did which crime. Names leave the database after two days, as today.
- Who plays here is not a player of the city until they start the bot. Banned players stay out.

## Pictures

Three ready pictures in the style of the game: empty seat, got through, caught. The names are in the text below, and
the buttons have colors (`style`, which the installed aiogram has).

The server cannot send files: requests of 25 KB got stuck in two of eight cases, and `Gateway` leaves files out.
So `scripts/banners.py` uploads the pictures once from the owner's computer and stores the `file_id` that Telegram
gives. The server then sends only that short id. **Without ids the cards are plain text**, so the pictures hold nothing
up. The owner sees them as a local page and approves the look first.

## How it is built

**Chosen: the existing dare, with a second kind of card.** Honor, scores, the white flag, leaving, the deleting of names
and edits that survive a restart are there already.

- `game/dares.py`, table `dares`: new columns `stake` (default 1), `message_id` (empty for inline cards) and `pictured`,
  each with a migration. A square card gets a random `inline_id` of its own that starts with `s:`. New first state
  `picking`, 60 seconds. The night guard is a row in `dare_people` with `tg_id` 0.
- `game/square.py`: the hours, the guard's guess, the numbers of a night. No Telegram.
- `bot/square.py`: opening and closing, the text «کُری», taps, reminders. A part of `App`, like `bot/dare.py`.
- `bot/telegram.py`: a filter for that one chat and only for «کُری» with an optional number (after `normalize`), and
  sending and editing a card with a picture. Other messages of the chat are neither passed on nor written down.
  The privacy text for players says that «کُری» is read there too.
- `deploy/telegram-gateway.js`: three more methods: `sendPhoto`, `editMessageMedia` and
  `setChatPermissions`. **The owner deploys the Worker by hand, before the new version.**
- `.env`: `SQUARE_CHAT_ID`; without it nothing of this exists. `SQUARE_LINK`: when it is set, results of dares in all
  other chats get the button «بیا میدون». It stays empty until the gate is passed.
- The square is **not** a neighborhood: `bot_added`, group commands and events skip it. Otherwise it would open group
  heists all day, and those need three people within three minutes.
- Reminders: a table of who asked, with the last day they were told. One message at 21:10, with a button to stop.

**Not chosen.** *A table and rules of its own:* cleaner to read, but honor, leaving and restarts would exist twice.
*Only the inline cards of today in a new group:* no work at all, but the seat stays empty for up to a day and nobody plays
alone. It is good enough for a trial with friends before anything is built.

## When something breaks

| What happens | What is left | What people see |
|---|---|---|
| Two people sit down at once | the first one counts | «یکی زودتر از تو نگهبان گذاشت. تو رأی بده!» |
| The author never picks a way | the card ends after 60 seconds, nothing moved | the card says so |
| The card does not reach the group | the row is deleted, the author can write again | nothing |
| Restart in the middle | the card is in the database | it goes on; open seats get two more minutes |
| Telegram away at 21:15 or 21:45 | the wanted state is compared at every tick, with growing pauses | it opens or closes late; the owner gets an alarm |
| The bot may not close the chat | the hours still count for cards | «میدون ۲۱:۱۵ باز می‌شه», at most once a minute; the owner gets an alarm |
| The square is crowded (12 requests in a minute) | every vote is counted | cards, rivals and results come first; new votes show later or with the result |
| Telegram refuses a picture | it is left out until the next start | the card is plain text; the owner gets an alarm |
| No answer, or "too many requests" | a new card: the row is deleted; an edit: it is tried again | no second card, and no picture is blamed |
| The group gets a new number | the bot follows it until the next start; cards that were open end unseen | the owner gets the number for `.env` |
| The group was a neighborhood before | what is open there ends, then that neighborhood has no group | no more heists or city events |
| No model | nothing: the square does not use one | no difference |

## The way from nobody to a public link

0. **Before building:** the owner sends the dare that works today to three to five people from that group, one by one, in
   a private chat. This tests the game itself. If nobody taps «تلافی», change the card before building the square.
1. The owner plays alone against the night guard, then with a second account.
2. Those three to five people come, invited by name. A few who play every night matter more than many silent members.
3. **The gate for `SQUARE_LINK` and a public link:** at least ten people played on four of seven nights. Both numbers are
   a guess of 2026-12-26.
4. After the gate: the throne, then the square as the group of «مرکز شهر», then neighborhood against neighborhood.

`/stats` gets a line for the square: people per night in the last seven nights, how many came on two nights or more, and
rounds against people and against the guard. Rounds against the guard stay out of the revenge rate of the dares.

## Calls made here, for the owner to check

90 seconds for the seat, 30 for votes, 60 for picking; stakes up to 3; four cards at once; every night, also Fridays;
the owner moderates by hand, which the half hour makes possible.

## Not known yet

- Whether edits count in Telegram's limit for a group (about 20 messages a minute, from secondary sources). If they
  do, four cards at once may be too many; the first full night shows it. In a simulation of 300 people with that limit,
  the cards alone sometimes need more than 20: half of the results come at once, nine of ten within 5 seconds, the
  slowest after 36.
- Whether people who do not know each other care about honor that buys nothing. Step 0 is the cheapest answer.
