# The behavior report

## Why

The owner wants to see how players behave, in the chat and on the page: who came, when, what they
tapped, when and where they stopped. It arrives as a clean PDF in the owner's private chat with the
game bot, where the hourly report already arrives.

Not wanted: a third-party analytics service, a second copy of the data, or anything that slows or
breaks the game.

## Approaches

1. **Add what is missing to the journal and build the PDF from it** (chosen). One record, and
   deleting an account already cleans it.
2. A table of events in the database. Easier to query, but the same data twice, with its own
   migration and its own deletion.
3. An outside analytics service. Player data leaves the server, and its script may be blocked in Iran.

For the output, the owner chose a PDF over CSV files and over charts in the admin panel.

## What is recorded in addition

- **The page:** opened, each tab and sheet that is shown, hidden or closed. `app.js` sends them to a
  new route that takes only a fixed set of names, so a page cannot write its own text into the
  journal. The number of them per player and minute is limited.
- **Where an action came from:** the chat or the page.
- **Blocking and unblocking the bot** in private.

The end of a page visit is best effort: a phone may stop the page without a word. Telegram never says
that somebody left a chat.

## A visit

Actions of one player, in the chat and on the page together, with no gap of 30 minutes or more. It
has a start, an end, a length, a place where it was, and a last action.

## The PDF

- First page: players who came, new and returning, visits, their usual length, chat against page,
  and who blocked the bot.
- When: visits by hour of the day in Tehran, and by day when the report covers several.
- What: the most used buttons, commands and tabs.
- Where they stop: the last action of visits.
- Players: one row each with visits, total time, actions, last seen and last action.

The player's number is read from the name that the journal already gives, so days that were recorded
before this change are reported too.

Players are shown by number, not by nickname, because a file in a Telegram chat stays after an account
is deleted.

## How the file travels

A server in Iran loses uploads of some 20 KB to Cloudflare, and the PDF is larger. So with a web
app the server offers the file under a random address for some minutes, kept in memory only, and
`sendDocument` carries that address: Telegram fetches the file itself. Without a web app the bot
uploads the file.

## When it comes

- Each day at 09:00 Tehran, about the game day before. No players: no file.
- On the owner's command `/behavior`, or `/behavior 7` for up to 30 days.

## When something breaks

| What | State | What the owner sees | What to do |
|---|---|---|---|
| Telegram cannot be reached | the day stays unsent | the file, later | wait |
| The bot restarts | sent days are remembered | no file twice | nothing |
| The PDF cannot be made | the game goes on | an alarm | tell us |
| The worker does not pass `sendDocument`, or Telegram cannot fetch the file | the day stays unsent | an alarm | update the worker |

Players see nothing of this. A failed visit record is dropped silently on the page.

## Constraints

- New packages: `fpdf2` and `uharfbuzz`, with what they need, for Persian shaping and right to left.
  Vazirmatn is already in the repository. They need the owner's approval, here and on the server
  (`scripts/deploy.py --packages`).
- `sendDocument` must be added to `deploy/telegram-gateway.js`, and the owner must paste the new
  worker into Cloudflare by hand.
- `/privacy` and README say that visits to the page are recorded too.
- Only `bot/telegram.py` imports aiogram, so a file gets its own message type in `bot/messages.py`.
- The journal is read and the PDF is made in a thread.

## Left to the builder

The names of the events, the layout of the pages, and the module boundaries.
