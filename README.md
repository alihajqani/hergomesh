# Hergomesh

A game of chaos inside Telegram, played in Persian. There is one shared city on one server, and every Telegram group is one of its neighborhoods. Players use nicknames to rob, betray and sue each other. An AI referee rates free-text plans and tells the stories.

- **In a group, with buttons:** group heists with a secret betrayal, a court, a robbery whose thief the group has to find, city-wide events and a night newspaper.
- **With a friend, in any chat:** a dare («کُری»). Say which way you will break in, true or not; your friend places one guard. The bot does not have to be in that chat.
- **Every day, for the whole city:** one puzzle, the plan of the day. Everybody gets the same four obstacles and seven things, and three tries. There are no dice, so results can be compared, and the result card gives nothing away.
- **In private chat, with free text or buttons:** a player takes on an operation, such as robbing the bank. They scout, train, get tools and then write the final plan. The chance to win comes from how many obstacles they can really solve; big jobs also need days in the gym. Buying by text first shows the price. A written plan that wins pays a tenth more than going without one. A full plan that misses by one point becomes a chase, not a loss. Anything a player thinks of becomes a new scene that the whole city can play.

The model only reads what a text means and tells the story. The code checks what the player has and moves the coins. Every roll is two real Telegram dice 🎲 🎲: the game shows the total to beat, Telegram rolls, and then the game decides.

Designs: [the first version](docs/superpowers/specs/2026-12-17-hergomesh-design.md), [the living city](docs/superpowers/specs/2026-12-20-living-city-design.md), [before strangers play](docs/superpowers/specs/2026-12-25-before-strangers-design.md): copies, automatic start, deleting an account and the load test, and [the square](docs/superpowers/specs/2026-12-26-square-design.md).

## Status

Operations, places that get harder after each win, offices, fights between players, the plan of the day, the new newspaper, "who did it?" and the officer who remembers are built. A few people have played operations; the rest is tested without Telegram and has not been played by people yet. On one trial with the real model, written plans of the day were read fairly in 5 of 5 puzzles.

The square is built and tested without Telegram; no evening has been played there yet. The same goes for the crew.

The dare is built and tested without Telegram. It has not been sent in a real chat yet, and it needs two settings in BotFather (see Setup).

The first version: the referee was tried with a real model on 30 sample plans. The Telegram part was played once by hand in a small test group; a won heist, the court and the city event have not been played there yet.

## Setup

You need Python 3.12 or newer and, to run the bot, a machine that can reach Telegram.

```bash
python3.12 -m venv .venv
.venv/bin/pip install "aiogram>=3,<4" "fpdf2>=2.8,<3" uharfbuzz
cp .env.example .env
```

Then fill in `.env`:

1. Create a bot with `@BotFather` and put its token in `BOT_TOKEN`. Leave privacy mode on.
2. `OWNER_ID` is the numeric id of your own account. Send the bot `/start` once, or it cannot send you reports.
3. For a news channel, make the bot an admin of the channel and put the channel's numeric id in `NEWS_CHANNEL_ID`.
4. For the dare, send `@BotFather` two commands: `/setinline` with a hint such as «از کجا میای؟», and `/setinlinefeedback` with 100%. Then start the bot again. Without the first one the game has no dare and shows no key for it. Without the second one a card that nobody taps is not counted and does not close after a day. Inline mode works in every chat of everybody who knows the bot; `/setinline` also turns it off.
5. `LLM_1_*` is the main model and `LLM_2_*` is the backup. A `KEY` may hold several keys, separated by commas: they take turns, and `DAILY_LIMIT` counts all of them together. Without a model the game still works, with ready-made texts.

## Try the referee before launch

```bash
python3 scripts/try_referee.py
```

This sends 30 Persian plans to the model and prints the difficulty, the texts and the response times. If the Persian is poor, change the model before you invite players.

```bash
python3 scripts/try_operations.py
```

This one tries operations: lazy, middling and careful plans for 10 scenes with the same tools, new goals, steps, and texts that must be refused. It passes when the careful plan beats the lazy one in at least 9 of 10 scenes. It takes some minutes, because a free model refuses many requests at once. `INCONCLUSIVE` means that the service left too many scenes unanswered to judge the model; run it again later.

Smaller trials, on a city that lives only in memory:

```bash
python3 scripts/try_early.py    # which texts does the model read as a whole plan?
python3 scripts/try_scenes.py   # careful and lazy plans for the five scenes of the first trial
python3 scripts/try_stories.py  # stories of two versions side by side, without saying which is which
python3 scripts/try_names.py    # does the model keep the names that players give to people and tools?
python3 scripts/try_moves.py    # does it find every move in one text, and what does a loss open?
python3 scripts/try_opening.py  # the first minute: answers that a new player writes
python3 scripts/try_daily.py    # written plans of the day: does a careful one beat a lazy one?
python3 scripts/try_speed.py    # how long do five game requests take, with this key and model?
```

## Run

```bash
.venv/bin/python -m hergomesh
```

Only one copy can run on a database: a second one stops at once and names the process that is running. The lock is the file `hergomesh.db.lock`; it may stay behind and needs no cleaning. A copy on another machine with the same token is not stopped, but the owner gets a `Conflict` alarm. Everything is stored in `hergomesh.db`.

### Start by itself

```bash
.venv/bin/python scripts/service.py install            # on a server
.venv/bin/python scripts/service.py install --tunnel   # at home, without an address of your own
systemctl --user start hergomesh
```

This makes systemd start the bot with the computer and ten seconds after a crash. It needs no root and starts nothing by itself. With `--tunnel` it also runs `cloudflared`; each time that gives another address, it is written to `WEB_URL` in `.env` and the bot starts again. Start that one with `systemctl --user start hergomesh-tunnel`. A bot that was started by hand has to be stopped first. `systemctl --user status hergomesh` shows how it is doing, `scripts/service.py remove` takes everything away.

### On a server that cannot reach Telegram

`api.telegram.org` does not answer from servers in Iran, but Cloudflare does. `deploy/telegram-gateway.js` is a Cloudflare Worker that passes on only the calls this bot makes, and only with a secret.

1. Cloudflare > Workers: create a Worker, paste the file, deploy. Keep Workers Logs off: the address of a request contains the bot's token.
2. In its settings add a **Secret** `GATEWAY_SECRET` (`openssl rand -hex 24`) and a custom domain, because `workers.dev` may be blocked.
3. In `.env`: `TELEGRAM_API_BASE=https://that-domain` and `TELEGRAM_GATEWAY_SECRET`.
4. For the page: a DNS record that points to the server (proxied), `deploy/game.nginx` with a certificate, and `WEB_URL` and `WEB_PORT=8090` in `.env`.
5. `deploy/hergomesh.service` is the systemd unit for a server with other programs on it. Only one copy of the bot may run: stop the old one, then move `hergomesh.db`.

A free Worker takes 100,000 requests a day for the whole Cloudflare account; when they are used up the bot waits until midnight UTC. Each message, edit, die and tap is one, and an idle bot needs about 9,000. Measured on a server in Iran on 2026-12-25: of requests of 10 KB to Cloudflare none got stuck, of 25 KB two of eight. So through the gateway every request has its own connection, and Persian text is sent as it is, also to the model.

### A new version on the server

```bash
.venv/bin/python scripts/deploy.py --check   # what runs there, and what would go there; changes nothing
.venv/bin/python scripts/deploy.py           # the bot is off for some seconds
```

`DEPLOY_HOST` in `.env` is the server, for example `root@example.com`. Only what is committed and pushed goes there, after all tests have passed here. The server waits until the referee has read the open plans, copies the database and changes the code. The new version has to reach Telegram within 90 seconds and stay up; otherwise the old one comes back by itself, with everything that was played meanwhile. Only if the old version cannot use the changed database does the copy come back, and the changed one stays in `data/broken-*`; delete that folder when you do not need it, because it holds data of players.

The work on the server goes on when the connection is lost; its report is in `/opt/hergomesh/.update/`. Settings, the systemd unit and the Cloudflare Worker are not touched. When `pyproject.toml` has other packages, add `--packages`; packages are not taken back.

### Copies of the database

The bot makes one copy a day in `backups/` (`BACKUP_DIR` in `.env`), checks that it can be read, and keeps the last 14. A copy from before each new version (`update-*.db`) goes after 14 days too. When a copy fails the owner gets an alarm. The copies are on the same disk as the game, so they do not help when the disk breaks: copy the folder to another place from time to time.

To go back to a copy, stop the bot first, and move the old files away together:

```bash
systemctl --user stop hergomesh      # or stop it where you started it
mkdir broken && mv hergomesh.db* broken/
cp backups/hergomesh-2026-12-25.db hergomesh.db
systemctl --user start hergomesh
```

What happened after the copy is lost. That includes deleted accounts: whoever left after that day is back, and has to be deleted again. For a copy at any other moment use SQLite's own command, because a plain copy of the file can miss recent data:

```bash
sqlite3 hergomesh.db ".backup backup.db"
```

## The web app

The same game as a page inside Telegram: a pixel city with a street, the news, the neighborhoods, the people and the job on one card. The page has no rules of its own. It runs inside the bot, sends what a player taps or writes to the same code as the private chat, and shows the answers. So a new scene, skill or neighborhood appears there by itself; faces and houses are drawn from names. Each player chooses one of five colours for the city. Dice on the page are rolled by the server.

To look at it on this machine, without Telegram, a token or a model:

```bash
.venv/bin/python scripts/webapp_preview.py
```

This prints two addresses, one for a known player and one for a new player. The city lives only in memory. `--model` uses the models of `.env` and costs real requests.

The fonts, Vazirmatn and Lalezar, are under the SIL Open Font License.

Telegram opens a page only from a public `https://` address with a valid certificate. Point such an address (a reverse proxy or a tunnel) at `WEB_HOST:WEB_PORT`, put it in `WEB_URL` and start the bot again: a «شهر» button appears next to the text box of the private chat. Without `WEB_URL` there is no page and no button, and the game stays as it is. If the port is taken, the bot writes that to the log and goes on without the page.

Telegram signs who opens the page, and the server checks that signature with `BOT_TOKEN` on every request; it is valid for two days. When a player closes the page while the referee is still thinking, the story comes to them in Telegram.

### The intro of a new player

While the first story waits for an answer, the page shows it as eight short frames: tomorrow's headline with the player's face, the ticking bag, the choice, what happened, and the city. «رد کن» jumps to the choice. The choice goes to the game as the same tap or text as in the chat, so it is paid once. With a web app the opening message in the chat also gets a button «▶️ ببین چی شد». The behavior report counts each player once in each step: who got the button, how far they came, who skipped, what they chose, and whether they took a step of an operation or came back on another day. The design is in [docs/superpowers/specs](docs/superpowers/specs/2026-12-26-intro-design.md).

## Admin panel

A read-only local dashboard shows active players, activity, operation outcomes, neighborhoods, model request counts and a recent action feed. It reads the same `DB_PATH` from `.env` as the bot and refreshes every 8 seconds. Run it in a second terminal while the bot is running:

```bash
export ADMIN_PANEL_TOKEN="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"
echo "$ADMIN_PANEL_TOKEN"  # paste this into the dashboard login
.venv/bin/python -m hergomesh.admin_panel
```

Open `http://127.0.0.1:8765` and enter the token. The panel binds to localhost by default, requires a token, and opens SQLite read-only. Keep the token private. Stop the panel with `Ctrl+C`.

## Logs, the journal and the hourly report

Everything is kept in `logs/` (`LOG_DIR` in `.env`), one file a day. Nothing is deleted, except the lines about a player who deletes the account:

- `hergomesh.log`: the program's own log.
- `journal-YYYY-MM-DD.jsonl`: what players write and tap, every message and die of the bot, every request to the model with its answer and time, and the warnings and errors. It has no Telegram ids: players are "بازیکن ۳ «nickname»" and groups are neighborhoods. Phone numbers and @usernames that someone writes are hidden. The way and the guard of a dare are not in it while the round runs, because the owner may play too.

Every hour in which someone played, the owner gets one message in plain Persian: what each player tried and how it ended, where someone got lost, and what broke. The model writes it from the journal; if it does not answer, the code sends counts instead. `/report` asks for the last hour at once. Errors, and three failed model requests in a row, reach the owner right away, at most every ten minutes. An alarm that could not be delivered is sent again.

When Telegram could not be reached for a minute or more, or the bot was off for ten minutes or more, the owner hears from when to when, as soon as the bot is back. The log has one line for such an outage, not one for each try.

To give the journal to an AI, turn it into one readable text:

```bash
python3 scripts/journal_export.py 2026-12-21 -o day.md
```

## The behavior report

Each day at 09:00 Tehran the owner gets a PDF about the game day before, in the private chat with the bot: who came, how often and for how long, chat against page, the hours, what was used, where visits ended and one row for each player (by number, without nicknames). `/behavior` sends it for the last day, `/behavior 7` for up to 30. A visit ends after 30 minutes of silence, because Telegram never says that somebody left. The page reports what it shows: opening, tabs, places and closing; closing is not always delivered.

It needs `fpdf2` and `uharfbuzz` (`scripts/deploy.py --packages` installs them on the server). Through the gateway the server cannot upload a file of this size, so with `WEB_URL` set Telegram fetches it from the web app, under a random address that works for 15 minutes. The Cloudflare Worker must be the current `deploy/telegram-gateway.js`.

## What is kept about a player

`/privacy` tells players what the game keeps, who sees it and that their texts go to a model service. The same screen, or `/forget`, deletes the account after a second question:

- **Gone at once:** nickname, coins, crew, skills, tools, office, and the text of their own stories.
- **Gone within minutes:** their messages in groups and in the channel, and their lines in the journal. If that fails, the owner gets an alarm and it is tried again every hour.
- **After 7 days:** the Telegram id. Until then nobody can start again, so that deleting is no way to collect the first coins twice. For a banned player the id stays, or leaving would lift the ban.
- **Stays:** numbers without a name, stories of a whole crew, where "somebody who left the city" stands in place of the name, and the daily copies for 14 days.

Copies that you make by hand keep the data of people who left. Delete them when you do not need them.

## In a group

Add the bot to the group. If you make it an admin (with no rights), it can check more reliably who may use `/settings`. An admin bot receives every message in the group, but the code reads only messages that start with `/` (and «کُری» in the square) and does not store the group's chat.

Everything can be played with buttons:

- **In private chat**, any text is played: a goal opens an operation, then each text is a step of it. Keys stay under the text box for jobs, the plan of the day, people, today's missions, your status, the richest players and a short help menu. A prisoner gets buttons to try an escape and, once in each stay, to hear something about the open job from a cellmate or to train. `/start` brings the keys; `/help` opens the short, sectioned guide; `/missions` shows three daily goals with coin rewards.
- **In a group**, buttons under the bot's messages start a heist, show the richest players and set the neighborhood. `/start` posts them again.

## The plan of the day and the newspaper

The puzzle changes at midnight UTC, 03:30 in Tehran. There are 21 of them in `hergomesh/game/cases.py`, and then they start again. The link on a result card, `t.me/<bot>?start=daily`, takes a new player straight to the puzzle; `/stats` counts them.

The newspaper comes out at 21:00 in Tehran, if the city has anything to tell. It goes to the channel and the active groups, and in private to players of the last three days whose group did not get it. They can stop that with a button under the paper. After a restart in the middle, only those who are still waiting get it.

## Who did it?

When somebody wins a theft and is not caught, their name stays a secret for six hours. The neighborhood that was robbed gets three clues and four suspects. Everybody may ask about one suspect, with an answer that only they see, and accuse one. If most of them name the thief, those who were right share 30% of the loot. A thief who gets away may keep the secret or boast. Until then the name is not on the page, in the channel or in the newspaper. It needs four players who were here in the last two weeks, and no model. Players without a group play the cases of the city center in private, with `/case`.

Every player also has an officer, always the same one, who brings up the last meeting. After an escape the officer is angry and harder to outrun, until an arrest or some quiet days.

## The dare

Write the name of the bot and a space in any chat, or tap «🥊 کُری» in the private chat. A list opens that only you see: which way you claim (door, window, roof) and which way you really take. A tap sends the card from your own account.

- The rival places the guard with one tap. In a group the others vote whether the claim is true, and the result comes a minute after the guard; in a chat of two it comes at once. It replaces the text of the same card.
- The stake is the crew, not coins (see below): one for getting through, two for catching somebody. Nobody can take more than 3 a day from the same person. The score of the two counts every round.
- «تلافی» under a result opens the list again, for the same rival. «پرچم سفید» ends the quarrel.
- A card is open for 24 hours. There are no dice and no model.

The card shows the Telegram name of the two who play, because their friends have to know them. Voters are not named. The names stay out of the journal and the model, and are deleted two days after the card ended. People on a card are not players of the city until they start the bot.

`/stats` shows how many of 100 finished cards got a revenge within a day. The target is 40; under 25 means that the card itself has to change.

### The crew

A «نوچه» 🧌 is a small-time helper that people win and lose in dares. One of them does one job in the city and is gone:

- **Goes to jail** instead of the player, who is free at once. The button is under every message about jail.
- **Goes scouting** for the open job and surely finds the next thing, without dice or energy. The button is on the card of the job.

A player can give out three jobs a day; the day starts at 03:30 in Tehran. Everybody starts with 10. On Saturday whoever has fewer than 10 has 10 again, and whoever has more keeps them. They cannot be bought or sold. `/me` shows how many there are; the link under every finished card, `t.me/<bot>?start=crew`, opens their screen, also for somebody who was never in the city.

`/stats` shows how many of the people who finished a round in seven days used one. After two weeks a third is good. The design is in [docs/superpowers/specs](docs/superpowers/specs/2026-12-26-crew-design.md).

## The square

One group for the whole city («میدون»), open from 21:15 to 21:45 in Tehran. For the rest of the day nobody can write there; the newspaper comes at 21:00.

- Somebody writes «کُری» or «کُری ۲». The number is the stake, 1 to 3 of the crew. The bot answers with a card on which this person secretly picks what to say and whether it is true.
- The card then has an empty seat. The first who places the guard is the rival; the others have 30 seconds to vote. Getting through wins the stake, a right guard twice the stake.
- After 90 seconds without a rival the night guard sits down. He is a bot, says so, takes nothing, gives one of the crew for the first win of a night, and learns the habits of each player from their last ten rounds there.
- After 12 requests to the group in a minute, new votes are counted but only shown when there is room again, or with the result.
- One open card for each person and four in the square. Nobody can take more than 6 of the crew a day from the same person there.
- «خبرم کن» in the pinned message brings one private message a night, at 21:10.

The square is no neighborhood: no heists, no court. The bot reads only «کُری» and `/start` there and stores nothing else.

To set it up:

1. Deploy the new `deploy/telegram-gateway.js` first, if the server uses it. An old one refuses the pictures and the closing of the chat.
2. Make a **supergroup**, put its number in `SQUARE_CHAT_ID` in `.env` and start the bot again. Without it there is no square. The link of any message there has the number: `t.me/c/1234567890/5` means `-1001234567890`.
3. Add the bot as an admin who may ban users. That right also lets it open and close the chat. If the bot was there before step 2, it took the group for a neighborhood; that ends by itself after the start.
4. Write `/start` in the group and pin the answer.
5. The cards are plain text until they have pictures: `scripts/banners.py draw` makes three on your computer, `scripts/banners.py upload` sends them once to your own chat with the bot and saves their ids in `hergomesh/bot/pictures.json`. Commit that file; the server needs nothing else.
6. `SQUARE_LINK` adds «بیا میدون» under finished dares in every other chat. Leave it empty until `/stats` shows four evenings of seven with ten people.

The design is in [docs/superpowers/specs](docs/superpowers/specs/2026-12-26-square-design.md).

## Commands

The commands still work. Only `/settings` and the owner's commands have no button.

| Where | Command | What it does |
|---|---|---|
| Private | `/start` | your name, a quick start and the main keys |
| Private | `/help` | the short guide with separate sections; `/help operation` opens operation help |
| Private | `/missions` | today's missions and unclaimed coin rewards |
| Private | `/daily` | the plan of the day |
| Private | `/dare` | what a dare is, and a button to send one; only with inline mode on |
| Private | `/case` | the open cases where you can ask, accuse, or are a suspect |
| Private | `/paper` | the last newspaper |
| Private | `/plan text` | the same as just writing the text; use `#nickname` to attack someone, who then has 10 minutes to answer. Without a text: your operation or the jobs |
| Private | `/people` | other players, to rob, attack, put a bounty on, bail out or break out of jail |
| Private | `/me` | coins, energy, the crew, skills, tools, jail, your weakness, the offices of your neighborhood, and the guard that answers attacks for you |
| Private | `/nick name` | change your nickname |
| Private | `/privacy`, `/forget` | what the game keeps about you, and deleting your account |
| Private | `/bounty name coins` | put a bounty on someone |
| Private | `/bail name` | get someone out of jail |
| Both | `/top` | the richest players and neighborhoods |
| Group | `/heist` | start a group heist |
| Group | `/here` | make this group your neighborhood |
| Group (admin) | `/settings on`, `off` or minutes | turn events on or off, or set the time between them |
| Owner | `/stats` | players, return rates, neighborhoods, the revenge rate of the dares, the evenings of the square and what the crew did |
| Owner | `/report` | the last hour, told by the model |
| Owner | `/scenes` | the newest scenes that players made |
| Owner | `/drop number` | remove a scene from the city; started operations go on |
| Owner | `/ban #number` | ban the author of that story, even after a nickname change |
| Owner | `/ban name` | ban whoever has this nickname now |
| Owner | `/hide number` | hide a story and remove it from groups and the channel (newspapers that were already sent stay, but `/paper` no longer shows it) |

## Tests

```bash
.venv/bin/python -m pytest
.venv/bin/python scripts/test.py   # the same, in parallel
```

How the whole game does in a busy hour, with hundreds of players who tap at random, a stand-in Telegram and a stand-in model:

```bash
.venv/bin/python scripts/load.py                  # 200 players at the same time, about a minute
.venv/bin/python scripts/load.py --players 60 --models 2 --minutes 20
```

It fails when something was logged as an error, a number is wrong at the end, or players wait too long, and it names what held the game up. Nothing leaves the computer.

If `pytest` is missing from `.venv`, run `.venv/bin/pip install pytest` first.

## Language

Code, comments and docs are in English. Persian appears only where the game needs it: the texts players read (`hergomesh/bot/texts.py` and, for the web app, `hergomesh/web/static/`), the names of players and places, the model prompts (`referee.py`, `judge.py`, `digest.py`), the owner's reports (`digest.py`, `journal.py`, `behavior.py`, `behavior_pdf.py`), the ready scenes and the ready stories of fights (`hergomesh/game/seeds.py`), the puzzles (`hergomesh/game/cases.py`), the sample plans in `scripts/`, and the tests of Persian spelling.
