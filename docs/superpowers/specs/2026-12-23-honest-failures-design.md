# Honest failures: alarms, one copy, a third verdict

Approved by the owner on 2026-12-23. The question behind it came from reading another team's agent
workspace: when this stops halfway, what is left, and who finds out?

## Why

- `App._alarm` cleared the alarms before it sent them, so an alarm raised while Telegram was unreachable was
  lost. On 2026-12-23 Telegram was unreachable twice for more than an hour, and 19 messages of the bot were
  not delivered. aiogram logged every failed try, about 3000 journal lines that day.
- A second copy of the bot refunds the open plans of the first one when it starts, so the player plays for
  free. The log of 2026-12-21 has a real `TelegramConflictError`.
- `try_operations.py` said NOT PASSED when the model service did not answer, as if the model were bad.

## What gets built

1. **Alarms** leave the list only after they are delivered. While Telegram is unreachable nothing is tried.
2. **Outages.** `Link` watches the `getUpdates` requests. Of a run of failures only the first is logged. After
   an outage of a minute or more the owner gets its start, end and length. The time the bot was off counts
   too, from ten minutes. Outages wait in the database until they are delivered.
   Measured on three days of logs: 23 blips of at most 22 seconds, 7 outages of 83 seconds or more.
3. **One copy.** The bot holds a lock on `<DB_PATH>.lock`; a second copy stops before it touches the city. The
   system frees the lock when the process ends, also after a crash.
4. **A third verdict**, INCONCLUSIVE, for when the unanswered scenes could still change the result.
5. **`CLAUDE.md`**, short: how to work here and the rules that the code cannot show by itself.

## Approaches

- **Chosen: the targeted fixes above.** Small, each against a failure that was seen.
- **A durable queue for every message.** More complete, but a die or an edit that arrives late confuses
  players, and only two group messages were lost in three days. Worth another look if players lose results.
- **The other workspace's agent machinery** (hooks, message bus, search engine). Made for many repositories
  and agents at once; too heavy here.

## Limits

- The lock works on one machine and one database. A copy elsewhere shows up as a Telegram `Conflict` alarm.
- Nobody can be told while the bot is off or offline; the owner hears when it is back.
- Alarms wait in memory: a stop before delivery loses the message, but the error stays in the log and the journal.
- A send that timed out may have arrived, so an alarm can come twice. That costs less than a missed one.
