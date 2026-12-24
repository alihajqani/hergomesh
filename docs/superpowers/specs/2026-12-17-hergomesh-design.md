# Hergomesh: design

Status: approved by the owner. Date: 2026-12-17.

Free-text plans (parts of sections 7, 8 and 9) are replaced by [the living city](2026-12-20-living-city-design.md).

## 1. Intent

A Persian chaos city inside Telegram, played under nicknames. One city, one server. It lives inside busy chat groups: people rob, betray, sue and gossip about each other. An AI referee judges free-text schemes and tells the stories.

Why: ship an original game now, before someone else does.

Success after one month: at least 1,000 players who did at least one action (a button tap or a plan).

## 2. Goals, non-goals, anti-goals

**Goals**
- One tap is enough to start playing. No signup.
- Big chat groups can play without the bot flooding them.
- The game keeps working when the free model is slow, down or gone.
- Every event can produce a story worth forwarding.

**Not in version 1**
- Payments, ads, donations
- Web version, map graphics
- Stat training, item market, jobs, travel
- Mayor, laws and coups (version 2)

**Anti-goals** (a failure even if the code works)
- Group admins remove the bot because it is noisy.
- Players' real identity shows through the game.
- A real person gets harassed through the game.
- The game gets the free model account blocked or slows Media Shield.

## 3. Approaches

| | Approach | Good | Bad |
|---|---|---|---|
| A | Small Torn City: fixed buttons only | cheap, easy to control | a menu, not chaos; this genre already exists |
| **B (picked)** | Torn ideas plus an AI referee | real freedom, new stories | needs a model, slower, harder to moderate |
| C | The model runs the whole world | most freedom | players can talk it into anything; numbers drift |

## 4. What we take from others

| Lesson | What we do |
|---|---|
| Torn's founder: it is often described as "more of a social platform with game mechanics layered on top" | group play comes first |
| Torn: a strong player can really change another player's day | theft, bounty, betrayal |
| Torn chains: a 5-minute timer restarts after each hit | neighborhood chain |
| Torn credits its writing and humor | a narrator with a clear character |
| Torn watches the money that enters and leaves the game | bail, fines and fees remove coins |
| DramaCourt: people like to judge each other's stories | city court with votes |

Sources: [Torn interview, PocketGamer](https://www.pocketgamer.com/torn/twenty-one-years-interview/), [chaining guide](https://sites.google.com/view/legit-labs/guides/chaining-guide). DramaCourt comes from the first idea talk and was not checked.

## 5. World

- **One city** in one database. A Telegram group that adds the bot becomes a **neighborhood** of that city. It is also the gang. The bot names it from a fixed list, not from the group title.
- A player belongs to the first neighborhood they play in, and can change once a week. Players with no group live in the city center.
- **City news channel:** the biggest stories.

### Two places to play

| | In a group | In private chat |
|---|---|---|
| Action | tap a button | write a plan |
| Who sees it | nobody sees the tap; the answer is a private popup | only the player, until they share it |
| Name shown | nickname | nickname |

- A first tap creates a player with a funny random nickname, for example "Suspicious Cat 47" (in Persian). `/start` in private chat lets them change it.
- The bot can send private messages only after `/start`. The popup invites the player to do it.
- An "I have a plan" button under group messages opens the private chat.
- Nobody has to type a command. Private chat has four fixed keys: jobs, people, my status, the richest. Group messages carry buttons for the next heist, the richest and the neighborhood.
- The jobs key offers three ready jobs (difficulty 1, 3 and 5) with their reward and the roll they need, or a free-text plan. The difficulty of a ready job is fixed; the model only tells its story, and cannot reject it.
- The bot keeps Telegram privacy mode on. It does not read the group chat.

### Noise control

- One open event per neighborhood, and by default one new event every 30 minutes. Players can start a heist themselves after a sixth of that time (5 minutes). Admins can change the time or turn events off.
- One message per event. It is edited, at most once every 10 seconds.
- A plan result goes to the player with a "Share it" button. Shared stories are limited per group per minute.

## 6. The drama engine (group play)

### Group heist

1. The bot posts a target. Players have 3 minutes to join and pick a role: driver, hacker or lookout. It needs at least 3 members.
2. Success chance: 30%, plus 5 points for each member above 3, plus 15 points if all three roles are filled, at most 85%. Loot: 200 coins per member, at most 2,000.
3. Each member then has 1 minute to secretly pick "Loyal" or "Betray" (default: loyal).
4. If the heist works: no traitor means equal shares. Exactly one traitor takes everything, and is not named. Two or more traitors tip off the police: traitors go to jail, loyal members share the loot.
5. If the heist fails, each member has a 40% chance of jail. If someone betrayed, the group reads how many sold it out, but no names. No court opens and the betrayal is not counted, because there was no loot.
6. When one traitor takes the loot, the group reads that "someone sold us out", and a court opens. The loot, the betrayal count and the title wait for the verdict, because `/top` would name the traitor.

### City court

- After a betrayal: the suspects are the heist members. Members vote for 5 minutes. A right guess: the crew gets the loot and the traitor goes to jail. A wrong guess: the innocent one goes to jail and the traitor gets the loot. A tie or no votes: nobody is punished and the traitor gets the loot.
- A victim of an attack can also sue the attacker, once a day. The group votes guilty or not guilty.
- Code applies the verdict. A player can be judged once a day.

### Neighborhood chain

Each success within 5 minutes of the last one adds a link. Each link raises rewards by 10%, up to double. Only links 3, 5 and 10 are announced.

### City-wide event

For example, a money truck. It appears in every neighborhood at the same time. Players tap to join. One neighborhood wins the pot by a draw, weighted by its number of taps: a big group has better odds, a small one can still win. This is the war between neighborhoods.

### Night newspaper

Once a day, the narrator writes the 5 best stories of the day with a sharp, funny voice. One model request for the whole city. What it contains now is in section 10 of [the living city](2026-12-20-living-city-design.md).

### Titles

Earned from behavior, shown next to the nickname: "Famous Traitor", "Neighborhood Pickpocket".

**Why this shape:** a heist or a city event needs **one** model request, however many people join. So big groups do not break the slow free model.

## 7. Plans and commands

| Command (private chat) | What it does |
|---|---|
| `/start` | the rules and your nickname |
| `/nick <name>` | change your nickname |
| `/plan <text>` | the free-form action, costs 2 energy. Target: `#nickname`. With no text, shows 3 ready jobs |
| `/people` | other players: rob (difficulty 3), bounty, bail |
| `/me` | coins, energy, jail, hospital, titles |
| `/bounty <nickname> <coins>` | put money on someone's head |
| `/bail <nickname>` | pay to free a friend from jail |
| `/top` | best players and neighborhoods |
| `/report` | also a button under every story |

Group commands: `/heist` (start one now), `/top`, `/here` (make this group your neighborhood, once a week). Admins have `/settings`.

## 8. Rules (starting numbers, tuned in the closed test)

- New player: 500 coins, safe from other players for 24 hours. Targeting a player ends this safety.
- Energy: maximum 10, plus 1 every 30 minutes. Joining a heist or event costs 1.
- Nicknames: 2 to 20 characters, unique, no links or `@`.

| Plan difficulty | Success chance | Lowest winning roll | Reward (coins) |
|---|---|---|---|
| 1 | 85% | 4 | 50 |
| 2 | 65% | 8 | 120 |
| 3 | 45% | 12 | 250 |
| 4 | 25% | 16 | 500 |
| 5 | 10% | 19 | 1200 |

- The die has 20 sides, as in Dungeons & Dragons. Plans and heists show the number to beat, wait 2.5 seconds, and then show the roll.
- A 20 doubles a reward from the city, but takes no more from a player. A 1 always ends in jail (or in hospital after an attack).

- Against a player: the reward comes from the target, at most 20% of their coins, and once per target per day.
- First plan of a player for the city (robbing a player does not count): always works. If the dice said no, it pays at most 250 coins, so that new accounts are not free treasure.
- Failed plan: 40% chance of 30 minutes in jail. A failed attack means 30 minutes in hospital instead.
- Escape: one try for each time in jail, by button. A roll of 12 or more means freedom; less adds 10 minutes.
- In jail or hospital: no plans and no heists. Voting is still allowed.
- Bounty: paid when placed, with a 10% fee that leaves the game. The first successful plan against the target collects it.
- Bail costs 200 coins, and the coins leave the game.
- Chain: the first success is link 1 with no bonus. The bonus never applies to coins taken from a player.

## 9. AI referee

The model does **not** decide who wins. One request per plan.

- Input: the plan (maximum 300 characters) and the two nicknames.
- Output:

```json
{"allowed": true, "kind": "theft", "difficulty": 3, "success_text": "...", "fail_text": "..."}
```

- `kind` is one of `theft`, `sabotage`, `attack`, `other`.
- Code rolls the dice, picks one of the two texts and changes the numbers.
- `allowed: false`: nothing is posted, and the energy is not returned.
- Invalid JSON or a value out of range counts as a failed request.
- Model reasoning ("thinking") is off.

Why: a player who talks the model into "this is very easy" only gets a small reward. No text can create more money than twice the table, and that only with a 20.

Heists, events and the newspaper use the model only to tell the story, after code has decided the result.

## 10. Model plan B

Three layers, tried in this order:

1. The free hosted model (the service Media Shield uses).
2. A paid backup: any OpenAI-compatible service.
3. No model: a Persian template story, and difficulty 3 for plans. A player's own text is not shown to others, because nothing checked it.

- A provider is only a URL, a key and a model ID in `.env` (`LLM_1_*`, `LLM_2_*`). The free service's name stays out of the repository, as in Media Shield.
- Go to the next layer on HTTP 429, 5xx, bad output, or 60 seconds without an answer (25 at first; the free service is often slower). After 3 failures in a row, skip that provider for 5 minutes.
- If the connection drops, ask the same provider once more after a second, then go to the next layer.
- The paid layer has a daily request limit, so a bug cannot create a large bill.
- Telegram IDs, usernames and phone numbers are never sent to a model.

**Facts**
- Media Shield, measured 2026-12-01: with reasoning off, a median of 12 to 16 seconds per request; with reasoning on, 30 to 120 seconds. Those were not game requests, so our speed is **not measured**.
- The free service says its capacity is limited and stability is not guaranteed.
- A paid backup, priced on 2026-12-17 for 30,000 requests a month (about 2,000 input and 400 output tokens each): **$16 to $32 per month**.
- **Not checked:** whether the paid backup accepts payment and use from Iran.

**Speed.** At 14 seconds and one request at a time, the bot does about 4 plans per minute. So:
- The bot replies at once ("The referee is thinking...") and edits that message later.
- Requests wait in a queue with a concurrency setting (start at 3, then measure).
- If the expected wait is over 60 seconds, the plan goes to layer 2, or to layer 3 if layer 2 is not available.

## 11. Safety

Rules shown at `/start`:
1. No sexual content. Anything sexual about a child means a permanent ban.
2. Game characters only. No real people.
3. No real politics, no insults about religion or ethnicity.
4. No real personal data (phone, address, photo).

Enforcement: the referee sets `allowed: false`; code removes links, `@` mentions and long numbers; 3 reports hide a story; the owner has `/ban` and `/hide`. A hidden story is also removed from the messages that show it, except the night newspaper. Group commands are answered once every 30 seconds.

## 12. Technical shape

- Python 3.12 or newer, aiogram 3, long polling, one process.
- SQLite in WAL mode. Postgres only when one process is not enough.
- Modules: `bot` (Telegram handlers), `game` (rules, no network), `referee` (providers, queue, fallback), `store` (SQLite), `news` (channel and newspaper).
- Tables: `players`, `neighborhoods`, `actions`, `bounties`, `events` (heists and city events), `event_members`, `votes`, `reports`, `shares`, `posts` (where a story was shown), `open_plans`, `seen`, `meta`.
- One open plan per player. Energy is taken when the plan is sent. All number changes happen in one transaction after the referee answers, and jail and coins are checked again then.
- Open heists and votes are stored with an end time, so a restart does not lose them. A plan that a restart cuts off gets its energy back at the next start.
- Telegram limits are about 20 messages per minute in a group and about 30 per second in total.
- Tests cover the rules and the fallback with a fake referee, without network.
- Packages (aiogram, pytest) are installed only after the owner approves.

## 13. Measures (the targets are guesses)

| Measure | Target |
|---|---|
| Players with at least one action, first month | 1,000 |
| Neighborhoods that played in the last 7 days | 20 |
| Come back the next day / after a week | 25% / 10% |
| Members joining one heist, median | 8 |
| Median wait for a plan result | under 30 seconds |

Also watch: groups that removed the bot, share of requests per model layer, reports per 100 stories.

## 14. Risks

| Risk | Answer |
|---|---|
| The free model ends or slows down | three layers |
| Player content gets the free account blocked, and Media Shield uses the same service | a separate key, or a separate account if the service allows it |
| Admins remove a noisy bot | noise control and `/settings` |
| Nobody joins | add friend groups before the public launch |
| Abusive content creates legal risk for the owner | rules, filters, no politics, fast bans |
| Extra accounts used to collect coins or votes | 24-hour safety, once per target per day, 20% limit, one vote per account |
| Telegram is filtered in Iran; internet cuts | accepted in version 1 |

## 15. Order of building

1. Game rules and storage, with a fake referee.
2. Referee layers and queue. Measure real speed and Persian quality on 30 example plans. **Gate:** if the Persian is poor, change the model before going on.
3. Group heist with betrayal and court, by taps. This is the first thing to test with friends.
4. Private chat: `/start`, `/plan`, `/me`, bounty, bail.
5. Chain, city-wide events, news channel, night newspaper, titles.
6. Moderation and admin settings.
7. One week of closed testing with 2 or 3 friend groups, then the public launch.

## 16. Needed before launch, not before building

- A server outside Iran that can reach Telegram.
- A bot token and a news channel.
- A separate model key for this project.
- A way to pay for the backup layer.

## Left to the builder

Persian texts, table columns, the referee and narrator prompts, and the files inside each module.
