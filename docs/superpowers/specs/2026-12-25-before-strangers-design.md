# Before strangers play: copies, automatic start, leaving, a busy hour

Approved by the owner on 2026-12-25 as four jobs. Friends can forgive a lost city or a bot that is off;
strangers cannot, and they may ask to be forgotten.

## What gets built

1. **A copy of the database every day** (`backup.py`), made by the bot itself so that a failure is an alarm.
   A copy gets its name only after it was read back. 14 are kept.
2. **Automatic start** (`scripts/service.py`): user units of systemd for the bot and, at home, for the tunnel.
3. **Privacy text and deleting an account** (`bot/goodbye.py`, `game/leave.py`).
4. **A busy hour** (`scripts/load.py`): the real game and its real queues, with players who tap at random.

## Decisions about leaving

- The row in `players` stays, empty and closed, because crews, votes and stories of others point at it.
- Nobody leaves in the middle of a fight, a heist, a robbery of an office, a case or a trial: others wait for the end.
- Coins that others had put on this head go back to them.
- The database changes in one transaction. Old messages and the journal come after it; the table `gone`
  remembers what is left to do, also after a restart.
- A nickname is free text and may be a word of the program (`thief`) or part of a longer word. So it is
  replaced only in sentences, never in the keys and codes of the stored JSON.

## What the load test found (all fixed)

| Found | Cause |
|---|---|
| Every tick and tap slower with the age of the city | no indexes; `tests/test_big_city.py` now reads the query plans |
| "The referee is reading it" stayed for good | the job was dropped meanwhile, and nobody caught that refusal |
| The game stood still for up to 0.7 s when an account was deleted | the journal was locked until its files were clean |
| 100 small queries took 600 ms in place of 0.6 | Python runs one thread at a time and each query gives its turn away, so a thread that never rests holds the game up; work on the journal now rests every 50 lines |

## How much it can carry

Measured on 2026-12-25 with a city of 3000, players who do something every 20 seconds, and a model that
answers in 14 seconds. Real players are slower, so read these as the worst minute, not as the size of the city.

| Players at the same moment | Referee questions without an answer in time: one model | two models |
|---|---|---|
| 30 | 1% | not measured |
| 60 | 17–26% | 0% |
| 100 | 50–62% | 9–18% |
| 200 | about 80% | not measured |

Without an answer the game goes on with its ready texts. Up to 200 players 95 of 100 first answers come within
a second. At 300 the limit of 25 messages a second to Telegram is full and they take 5 seconds; at 1000, minutes.
The processor is never the limit.

## Approaches

- **Chosen: copies inside the bot, and systemd.** Both are there already and a failure is heard.
- **Docker and cron.** One more thing to download, and a cron job that fails tells nobody.
- **Deleting the whole row of a player.** Simpler to explain, but it breaks the crews, votes and trials of others.

## A server in Iran (added the same day)

The owner's server cannot reach Telegram. It uses a Cloudflare Worker of its own, not the one of another bot on
that server, so that a change here cannot break the other. Connections from there to Cloudflare stall after
some 20 KB, so requests are small and never share a connection. An answer that is not from Telegram (a wrong
secret, the daily limit of Cloudflare) counts as "Telegram cannot be reached": the bot waits and tries again.
Not measured yet: the real model from that server, and how long such a server stays connected.

A new version goes there with `scripts/deploy.py`. The part on the server (`deploy/update.py`) runs by itself,
because that server drops connections. It judges a version by one thing that cannot be true by accident:
Telegram answered it after the old one had stopped. Going back keeps the database, so no move is lost.

## Several keys for one model (added the same day)

The free model answered 503 while a player was playing. The main model is to come from AvalAI
(`deepseek-v4.1-flash`), whose credit is spread over several keys, so the keys of a provider take turns.
A key that is refused (401, 402, 403) rests for ten minutes, a crowded one (429) as long as the service says,
and the same request goes to the next key. When the service itself fails (5xx, too slow) the other keys are
not tried: the next provider is. Not chosen: a provider for each key. The first key would always run out first.

Measured from the server on 25 December, 185 requests, texts of up to 500 characters:

| At once | Median | 95 of 100 within | Without a usable answer |
|---|---|---|---|
| 10 | 3.2 s | 5.7 s | 1 of 40 |
| 20 | 3.1 s | 5.6 s | 0 of 40 |
| 40 | 3.3 s | 5.5 s | 1 of 60 |

The gate of `try_operations.py` passed with 10 of 10. A request cost 123 toman on average, with 82% of the
prompt from the cache of the service; without the cache it is about 225. The two answers that could not be used
offered a skill as a tool, for the same goal. 9 of 101 final plans had written instead of spoken Persian.

The game sends only `LLM_CONCURRENCY` requests at once (3), the same number for both providers. Python on that
server allows 6 threads, so a higher number also needs a bigger thread pool.

## Limits

- The copies are on the same disk. A second place is a decision of the owner.
- Going back to a copy brings back accounts that were deleted after it.
- Deleting an account looks for the name in every story: 0.2 s in a city of 3000, and longer in a bigger one.
- The load test knows nothing of the real Telegram or the real model: no refused request, no slow network.
