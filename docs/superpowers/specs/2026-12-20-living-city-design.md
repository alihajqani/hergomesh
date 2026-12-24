# Hergomesh: the living city (design)

Status: approved by the owner. Date: 2026-12-20.

This adds to [the first design](2026-12-17-hergomesh-design.md). It replaces how free-text plans work there (the `/plan` text in section 7, the odds of free-text plans in section 8, and section 9). Everything else in that design stays.

Items marked **(call)** were decided by Claude, not by the owner. They are the first things to check. All numbers are starting values, to tune in the closed test.

## 1. Intent

The owner wants a text game that feels realistic:

- **Preparation decides.** A thief first studies the bank, trains, gets tools and plans the way out. Robbing a bank with a wheelbarrow fails. A nearly perfect plan can win. The judge is neither very strict nor very easy.
- **Any scenario.** The bank and the street fight were only examples. Players can try anything.
- **The game grows by itself.** When someone wants to fight, the game works out that a fight needs strength, strength needs a gym, and a hit-and-run needs a way out. When the other side learns to chase, escaping gets harder.
- **Everyone has a persona.** A bank manager may be afraid of cockroaches. A player who finds that out can use it.

**Today:** one text gives one difficulty from 1 to 5 and one roll. The prompt in `referee.py` rates how *big* a plan is, not how *good* it is, so a careful bank plan has no advantage over a silly one. The game stores no body, tools or discoveries.

## 2. Goals, non-goals, anti-goals

**Goals**
- Careful preparation clearly raises the chance to win.
- The code contains no scenario. It knows only goals, obstacles and ways to solve them.
- All players share the same city, and it gets harder where players win.
- A new player can still win something in the first minute, with one tap.

**Not now**
- Voice.
- Several players in one operation. The group heist stays the team game.
- Trading tools between players, real money.
- Separate muscles. Biceps and triceps can appear in a story, but count as strength. Height and weight are story only. **(call)**

**Anti-goals**
- A player wins by claiming things they do not have.
- A player talks the model into coins.
- The game uses a real person's real fear, or teaches a real crime.
- The game stops when the model is down.

## 3. Approaches

| | Approach | Good | Bad |
|---|---|---|---|
| 1 | Build every scenario fresh, for each player | simple, endless | the same bank differs for two players; the city learns nothing |
| 2 | Shared city from zero: the first try creates the scenario for all | one world, real growth | empty on day one; bad scenarios stay until removed |
| **3 (picked)** | Shared city with about 20 ready scenarios | full on day one; the model has good examples; works without a model | more work first; needs tools to remove and merge scenarios |

Also dropped: writing every scenario by hand (it runs out), and letting the model run the world (players can talk it into anything, and the numbers drift).

## 4. The building blocks

**Scene**: one thing that can be done in the city, shared by everyone. It has a title, one line of description, a kind, a tier from 1 to 5, obstacles, and often a character.

**Obstacle**: something in the way. It has 2 or 3 solutions. Some obstacles are hidden until a player scouts them.

**Solution**: one *thing* the player must have. There are four types:

| Type | Examples | How to get it |
|---|---|---|
| Skill, with a level from 1 to 3 | strength, forging, cooking | training, or coins |
| Tool | motorbike, fake uniform | coins, or a risky free way |
| Secret | the guard changes at 2 o'clock; the manager fears cockroaches | scouting |
| Helper | the tea man at the bank | coins; works for one job only |

**Character**: a name, a role and a weakness. The weakness is stored as a secret and is never shown before a player finds it.

**The tier fixes the limits.** The model proposes a tier; the code sets the rest, so an easy scene cannot have a big prize:

| Tier | Obstacles | Of these, hidden | Reward (coins) |
|---|---|---|---|
| 1 | 2 | 0 | 180 |
| 2 | 2 | 0 | 320 |
| 3 | 3 | 1 | 600 |
| 4 | 5 | 1 | 1000 |
| 5 | 6 | 2 | 2400 |

Rewards of tiers 1 to 3 were 100, 240 and 500 until 2026-12-23. A tap on the "hard" quick job then paid more for each energy than a fully prepared job of these tiers, so they went up and the quick jobs went down: 50, 150 and 700 coins for the three on offer (`CITY_PAY`). What a plan can take from another player did not change. **(call)**

**Big jobs need training.** A scene of tier 4 or 5 has one visible obstacle that only a skill solves, at level 3 for tier 4 and level 4 for tier 5. A body starts at level 2 at most, so this takes days in the gym, or a coach. A tool, an unlisted thing or a clever idea does not solve it. If the model's draft has no such obstacle, the code turns the obstacle with a skill into one; with no skill at all, the scene becomes tier 3. **(call, after the owner played the first version: the bank was too easy)**

**Effects** are a closed list: coins from the city, coins from a target player, or freeing a jailed player. A scene cannot invent another effect.

## 5. An operation, from start to end

```
Day 1  you:  I stand outside the bank and watch the guard
       game: Found: the guard changes at 2. For 5 minutes nobody is at the door.
Day 2  you:  I make friends with the bank's tea man
       game: Found: the manager is terrified of cockroaches.
Day 3  you:  I buy a motorbike and leave it at the corner
       game: 300 coins paid. Your way out is ready.
Go     you:  At 2 I go in, drop the cockroach down his collar, take the key
             and leave on the motorbike
       game: guard ✓  key ✓  way out ✓  camera ✗
             65%: you need 8 or more... 🎲 11. You won!
             But the camera has your face. The police are after you.
```

1. **Goal** (free; since 2026-12-23). Opening a card by button never costs energy. A written goal uses the model, so goals and small talk share five free texts a day, refused ones too, and then cost 1 energy. The player writes what they want. The model either picks a scene that exists or drafts a new one. The player sees the job card: the visible obstacles and what they already have.
2. **Preparation** (1 energy per step). Text, or buttons for scouting, training and buying.
3. **Go** (2 energy). The player taps "Go" and writes the final plan, at most 500 characters. They may do this at once, without preparing.
4. **Result.** A line for each obstacle, the chance and the total to beat; then two real Telegram dice fall under that message; after about four seconds a new message gives the dice, their total and the story.
5. **Chase**, if the player won but left an obstacle unsolved, or had every obstacle solved and missed by one.

**A plan that comes too early (added on 2026-12-21).** When a step is a whole plan, the game keeps its text with the open job and shows one button that carries out that same text. It costs no energy and uses up no free chat. The button stops working when a newer plan replaces it, the job is carried out, or the job is closed. A text over the plan limit is not kept; the player is told to shorten it. **(call)**

**A lost job opens a door (added on 2026-12-23).** A loss gives away one thing about the first obstacle that broke the plan: a secret, or else a thing that helps. When those obstacles have nothing to tell, it is a secret of a solved one, because the tools of this plan are gone.

**The player's own names (added on 2026-12-23).** When a player calls a helper or a tool by a name, the job keeps it: the offer, the card, the result and the referee use it. The code takes a name only if its words are in the player's text. What the thing is and what it costs still comes from the game. A name stays for the whole job, also when the player leaves it out later, and goes with a helper or a tool that a lost plan took.

**Told beat by beat (added on 2026-12-23).** The model writes for each obstacle a line for when it goes well and a whole ending for when it does not, in the order in which things happen, and the code builds the story from the obstacles that it accepted. What went well is told above the dice. The story turns at the first obstacle in that order that is not solved, or at the last one. Under the dice comes one whole ending: the job is done, it is lost, or it is done but somebody heard it (a won job with an open obstacle, where the police come). A first version had one short sentence there; its losses stopped in the middle and the player could not tell how it went.

**Several moves in one text (added on 2026-12-23).** Up to three are shown as a list with their price, and one button carries them out in order. A move that is refused, or jail, ends the list.

**A message after a loss (added on 2026-12-23).** When the model answers, somebody from the story writes to the player some seconds later and opens a new way past the obstacle that broke the plan: a secret, in this job only, at most two for one job. **(call)** The proposal also allowed a helper; a secret is enough, and adds nothing to the shared city.

**Jail (added on 2026-12-23).** Once in each stay a prisoner may hear one thing about the open job from a cellmate, or train strength. Both are free. A prisoner can always open a card and look at it (added on 2026-12-24), but takes no step before being free. A message to a prisoner never comes without a button.

**The first minute (added on 2026-12-24).** The first tester who came alone lost twice, sat in jail twice and left after four minutes, without seeing an operation. So a new player now lands in the middle of a story: a ticking bag on a bus and a man in a suit who runs after it. Two answers are ready and need no model; an answer of their own is told by the model, or by a ready text without one. This first job always works, costs nothing and pays 100 coins once. The bag also holds an expensive suit, which solves the first obstacle of a small operation, and its button stands under the story. A row in `openings` keeps the state, so the story waits through a restart. A text with another goal goes to that goal. Who has played before does not see it.

**What a scout finds first (changed on 2026-12-24).** An unseen obstacle, then what helps with an obstacle that the player cannot solve yet, and only then the rest. The card and the last screen before the dice name the open obstacles of this job; a fixed example from another scene misled a tester.

**Beginner's luck** is for the first job for the city. Robbing a player neither has it nor uses it up, and the chance of a robbery stands on the player's card before the button is pressed.

A player has one open job. It is dropped after 7 days without a step (training counts, so that days in the gym do not end it), or by a button. After a lost operation the job stays open with everything the player found, so they can prepare better and try again. **(call)** The same scene can be won once a week by the same player. **(call)**

### What a private text means

In this order: an answer to somebody who is attacking; an answer to an open chase; an answer the bot asked for; a step of the open job; a new goal. A text with no goal in it ("hello") gets a short answer and its energy back, at most 5 times a day (together with goals).

### Steps

- **Scout:** 70% chance. It reveals, in this order: a hidden obstacle, a secret, a hint about a solution. What is found always comes from the stored scene. The model never invents a finding.
- **Buy a tool:** always works. The price is one of 50, 100, 200, 400 or 800 coins; the model picks the class and the code the number.
- **Get a tool for free** (steal, borrow, build): 50% chance.
- **Hire a helper:** paid like a tool.
- **Train:** see section 6.
- A double one in scouting or in getting a tool for free ends in jail, as everywhere in the game. Both steps roll real dice under the card, and the card comes again below them.

Simple tools work for one operation and strong ones for three. A lost operation also loses the tools used in it. **(call)**

### The chance

**The dice (changed on 2026-12-20).** Every roll in the game is two animated Telegram dice (🎲 🎲). Telegram decides their numbers, so the bot cannot choose them and nobody can say it cheated. Because of that, the game first shows the chance and the total to beat, then rolls, and only then decides. A chance in percent becomes the total of two dice whose real odds are closest to it; when two totals are as close, the player gets the easier one:

| Chance from the formulas | Real chance shown | Total needed |
|---|---|---|
| 85, 80 | 83% | 5+ |
| 75, 70 | 72% | 6+ |
| 65 to 50 | 58% | 7+ |
| 45 to 35 | 42% | 8+ |
| 30, 25 | 28% | 9+ |
| 20, 15 | 17% | 10+ |
| 10 | 8% | 11+ |
| 5 | 3% | double six only |

**One short (added on 2026-12-21).** When every obstacle of an operation is solved and the total is exactly one below the total needed, the job is not lost: the police notice, the player keeps the tools and helpers, and the chase of this section decides. A clever idea is half an obstacle, so it does not count as solved. A double one is still a disaster.

**The pay for writing (added on 2026-12-21).** «بی‌نوشتن برو» gives the same chance as a good written plan, so a written plan that wins pays 10% more coins. Coins, not chance, because two dice move in big, uneven steps. A player who wrote a plan keeps this pay when the model does not answer and the listed solutions are used. The extra is added after a double six, and a chase carries it. **(call)**

A double six always wins and a double one always loses (each about 3%, where a 20 and a 1 were 5%). Escaping from jail needs 8 or more (42%, was 45%). A die that does not arrive is rolled by the game, and the result still shows both numbers. In a group popup (escape from jail) there are no dice, only the numbers.

`chance = 5% + 80% × solved obstacles / all obstacles`, rounded down to a step of 5%. Hidden obstacles count even when the player never found them.

| Solved, out of 4 | 0 | 1 | 2 | 3 | 4 |
|---|---|---|---|---|---|
| Chance | 5% | 25% | 45% | 65% | 85% |

An obstacle is **solved** when the plan uses a thing that the player really has, and either the scene lists it as a solution or the model says it would plausibly work. So players can be creative with what they own. The code checks possession and skill level; the model's word is not enough. For each use the model must also quote the player's own words, and the code checks that they are in the plan; the same words do not solve two obstacles. Without this rule the model finished lazy plans with whatever was in the bag.

A clever idea without any thing counts as **half an obstacle, at most once per plan**. This keeps free text useful, and limits what a smooth talker can gain. **(call)**

A double six doubles the reward if at least half of the obstacles were solved; otherwise a 5% plan, which can only win with a double six, would always be paid double. A double one means jail, as today. Other lost operations have a 40% chance of jail, as today. The "first plan always wins" gift stays for the ready jobs only.

### The chase

The player has 10 minutes to write how they get away.

`chance = 35% + 10% × breath level + 20% with a vehicle or a prepared way out + 10% for a good idea`, at most 85%.

Caught means half the reward is lost, and 30 minutes in jail. No answer means a roll without the idea.

## 6. Body, skills and persona

- Three body skills: **strength, breath, martial arts**. Levels go from 0 to 5. A new player gets 3 points at random, at most 2 in one skill.
- Scenes can add other skills, such as forging. They start at 0.
- **Training:** once a day per skill, 1 energy. Three training days raise the level by one. A gap of more than 2 days resets the progress, but never the level.
- **Coins instead of time:** a coach gives one level for 400 × the next level, once every 3 days per skill.
- **Weakness:** each player gets one at random from a fixed list of 32 harmless, funny ones. The player sees it on `/me`. The game never asks for a real fear. After a won attack that used it, the player gets a new one.

## 7. Against another player

A goal with `#nickname`, or the attack button on a player's card, becomes a contest. There are no obstacles: the other player is the obstacle. There are four kinds: a fight, a burglary, a con and a prank. Each one names the skills and tools that help the attacker and the defender. Somebody in jail or hospital can only be burgled.

1. **Attack** (2 energy). The attacker can prepare first: train, get tools, or study the target's weakness (1 energy, 50% chance).
2. **Answer.** The defender is told what is happening and has 10 minutes to stand or run, with a button or in their own words. The words are rated by the model with the prompt that rates steps. Neither player ever sees what the other one wrote.
3. **No answer:** the standing guard answers. It is the defender's skills plus up to 2 tools that they picked before. A defender who cannot answer (no private chat, "do not disturb", jail, hospital, or a message that did not arrive) does not delay it: the guard answers at once.
4. **Roll.** `chance = 50% + 5% × (attacker's points − defender's points)`, from 10% to 85%.

   | Points | |
   |---|---|
   | Best fitting skill | 2 per level |
   | A fitting tool (one) | 2 |
   | The other side's weakness (attacker only) | 2 |
   | A text in their own words that fits | 1 |
   | Answering in person, standing | 1 |
   | Running away: a head start | 2 |

   Who runs away uses breath and a vehicle instead of the skills and tools of the fight.
5. **Pursuit.** After a won attack the victim has 10 minutes to go after the attacker: once, 1 energy, one roll, with breath as the skill and a vehicle as the tool. If the attacker is caught, the coins that are left go back and the attacker spends 30 minutes in hospital. A victim chooses between this and a lawsuit: an open lawsuit ends the pursuit, and coins that came back cannot be sued for.
6. **A lost attack.** A lost fight means 30 minutes in hospital. A lost burglary or con means jail with the usual chance. A lost prank, or a victim who got away, costs nothing more. The victim loses coins but never goes to hospital. **(call)**

An attack takes 20% of the target's coins (a prank 10%), at most 250. One attempt per target per day, 24 hours of safety for new players, bounties and the right to sue stay as in the first design. New: at most 3 attacks per day against one player, picked pockets included, and one open contest at a time for each player, on either side. **(call)**

The quick "pick a pocket" button stays as it is.

Attacks wait in the table `fights`, so a restart does not lose them.

**Freeing a friend** is an operation: the ready scene of the jail, with the friend's name on the card. Winning frees them and pays no coins, even if the helper is caught on the way out. It is over when the friend is out for another reason.

Not built yet, because each needs a prompt trial first: stories of contests written by the model (they are ready texts now), a separate point for a really good idea, and an answer of the attacker to the pursuit.

## 8. The city grows

**New scenes.** The goal request sends the model a short list of scenes that could match, and two good examples. The model answers with the number of a scene, or a draft. The code checks the draft (tier, number of obstacles, types of solutions, text lengths) and cleans the text. A bad draft counts as a failed request. New tools and skills join the shared list the same way. Each player can add at most 3 new scenes a day.

**Harder after each win.** The scene closes the hole that was used, and the model writes the repair in the background:
- A used secret stops working. If it was the character's weakness, a new person takes the job.
- One obstacle gets a new solution in place of the used one.
- Every second win adds an obstacle, at most 2 more than the tier has.
- The reward rises by 10% per win, up to 50%.
- After 7 days without a win, one extra obstacle goes away: the guards relax.

Without a model, the used secret is removed and the other solutions stay.

**Each neighborhood has its own places (added on 2026-12-24, asked by the owner).** The bank of one neighborhood is not the bank of another. A neighborhood plays the scene of the city until somebody wins there; then it gets a card of its own (`places`), and all of the above happens to that card only. A job belongs to the neighborhood where it was started. What was built, without a model:

- Every used secret is closed. Without one, a single used tool or helper is closed, also for the referee: a clever plan does not bring it back for that obstacle. A skill is not a hole.
- A weakness from a ready list (`NEW_SECRETS`) takes the place of the closed way. The next player has to find it.
- The added obstacles are ready ones too (`NEW_OBSTACLES`). One goes away for each week without a win.
- Only somebody with an office, such as the bank manager, is replaced after a used weakness.
- The scene of the first minute never changes, because its first obstacle must open for every new player. **(call)**
- The result, the card and the page say what was closed, never the new weakness.

**Other neighborhoods.** A new job starts in the player's own neighborhood. Before its first step, a button on the card moves it to the same place in one of the eight liveliest neighborhoods, with the pay, the repairs and the office holder of that place.

Not built yet: repairs that the model writes, and `/merge`.

**A started job is safe.** It keeps the scene as it was when the job began, so nobody loses three days of work because someone else won first.

**A shared secret is not enough.** Each player must find it in their own job before it counts.

**Every ready scene can pay for itself.** Its cheapest route costs no more coins than it pays. A secret is free, and a skill counts only where nothing else works, because training costs days, not coins. A ready thing keeps the price of the city even when a player named it first.

**The ready scenes.** About 25, written while building (five of them from the ideas of a trial) and read by the owner before launch. They follow well-known story patterns (heist, con, prison break, revenge, rivalry), without names or text from real films.

**Owner commands:** `/scenes` lists the newest ones, `/drop number` removes one, `/merge a b` sends future goals for `a` to `b`. A job card has a report button, and 3 reports hide a scene.

## 9. Offices

The owner's example: a certain player *is* the bank manager in this area.

- Some characters of the ready scenes are offices, such as bank manager or prison guard. Each neighborhood has one holder per office.
- A free office is taken for 500 coins and lasts 7 days. It pays 100 coins a day. A player holds one office at a time.
- An office is taken only in the player's own neighborhood. Who moves away keeps it until its days are over.
- The holder stands on the card in place of the ready character. If another player holds the office of a place, they are told when the operation starts and have 10 minutes to put a guard on one obstacle, with a button. The guard takes 10% off the chance, or 20% if the holder owns a tool or skill that fits this obstacle. They can also let it go.
- The dice wait for the answer in the table `raids`, so a restart does not lose the operation. A holder who cannot answer (no private chat, "do not disturb", jail, hospital, or a message that did not arrive) does not delay it: the dice fall at once.
- The holder's own weakness replaces the character's. The robber must scout it.
- A successful robbery ends the holder's time in office. Stopping one pays 100 coins, at most once a day.
- Not built yet: a defence in the holder's own words, rated by the model. It needs a prompt trial first.

All numbers here are **(call)**.

## 10. Every day: the plan of the day and the newspaper

Added on 2026-12-24. The rest of the game differs for each player, so two people had nothing to compare. All numbers here are **(call)**.

**The plan of the day** is one puzzle for the whole city: four obstacles, seven things, three tries.

- Each thing is used once, and the puzzle has a trap: the first idea takes a thing that another obstacle needs.
- No dice, no energy, no tools or skills of the player. It can be played in jail. Only this makes results comparable.
- It pays 300, 200 or 120 coins, for the first, second or third try.
- By buttons it needs no model. In the player's own words, the final-plan request of the referee reads it, and may accept a use that is not listed.
- Marks: solved, close (the thing belongs to another obstacle, or there is an idea without a thing), or no. What was right stays right in the next try.
- A text that is refused, solves nothing or gets no answer from the model costs no try. At most 3 such texts a day are read, except when the model gave no answer.
- The answer is told after the third miss, and to everybody in the newspaper of the next day.
- The result card has squares only, no answer and no nickname. The player sends it with Telegram's own share button, or once a day to their group.
- A new player who comes by the link of a card plays the puzzle first; the opening story follows.

**The newspaper** is put together by the code: the five best stories, what changed in the city, the attacks of the day, the puzzle, the answer of yesterday, and who is wanted. The model only tells the stories, with one request.

- The edition is stored before it is sent, and `paper_posts` remembers who got it. So a restart serves the others, and nobody twice.
- While Telegram cannot be reached, it waits.
- Most players have no group, so it also goes to them in private, with a button to stop it. After three days without playing it stops by itself.
- When one of its stories is hidden later, everything the model wrote from them goes.

## 11. Who did it, and the officer who remembers

Added on 2026-12-24. All numbers here are **(call)**. Neither part needs a model.

**The case.** Until now a robbery was a story about a stranger: the group read a nickname and had nothing to say. Now the deed is known and the person is not.

- A won theft without a chase, or with a successful one, opens a case in the neighborhood that was robbed. The first minute, freeing a friend and other kinds of jobs do not. There is one open case for each neighborhood, and one a day for each thief.
- The four suspects are real players who were here in the last 14 days, neighbors first. Who was in jail or hospital has an alibi. With fewer than three others there is no case: a made-up suspect would only tell that the others are real.
- Of the three clues, up to two name a tool or helper that was really used, and the rest are ready ones. All three fit the thief, and every other suspect misses at least one. So "does not fit" is certain, and "fits" is not.
- Everybody asks once, about one suspect, and hears of one clue. The next one who asks about the same suspect hears of the next clue. The answer is a popup, so nobody else sees it. The group has to put the answers together, and the thief can lie.
- Everybody accuses once. The message counts the accusations. After six hours the suspect with the most is the one the neighborhood means.
- The thief is named: 30% of the loot goes to those who were right. This moves coins and makes none.
- An innocent is named: 50 coins as an apology. Only the number of those who were right is told, not the name.
- A thief who gets away while at least two people guessed gets 15% of the loot, at most 150 coins, and a button to boast. Without the boast the name stays a secret.
- While it is a secret, the story is not on the page, in the channel or in the newspaper, and cannot be shared.
- Innocent suspects hear of it in private, at most once a day, unless they asked not to be disturbed.
- A case is an event, like a trial. It is sent again when it did not arrive, and it does not end while Telegram cannot be reached.

**The officer.** Each player has one of seven officers for good. The table `officers` keeps the last meeting, and a ready line brings it up after the next one: jail, a chase, breaking out, or the end of a case. Each escape makes the officer angrier, up to three steps, and each step takes 5% off the chance of the next flight. An arrest calms the officer at once, and two quiet days take one step off.

Not built yet: the officer does not come up after fights and group heists.

## 12. The dare («کُری»)

Added on 2026-12-24, approved by the owner. Built and tested without Telegram; not yet sent in a real chat. A dare is a duel between two people who know each other, in any chat, also where the bot is not a member. It needs no player, no dice and no model. The numbers of the honor were given by the owner; the other numbers are **(call)**.

**Approaches**

| | Approach | Good | Bad |
|---|---|---|---|
| **1 (picked)** | Everything in the inline list of the same chat | a revenge takes two taps and nobody leaves the chat | a list of nine rows |
| 2 | Pick the way in the private chat of the bot, then send the card | simple steps; everybody starts the bot | each revenge leaves the group, and revenges are what we measure |

**The round**

1. The attacker writes the name of the bot in any chat, or taps «تلافی» on a card. An inline list appears that only they see: nine rows, one for each pair of a claimed and a real way (door, window, roof). A tap sends the card from their own account.
2. The card shows the claim, never the real way. The buttons hold a random code and the place of the row in a secret order, because a client can read what is in a button.
3. One tap of the rival puts the guard at one way. The first one who dares is the rival; a revenge is only for the person it is meant for.
4. In a group, everybody else votes from the start: is the claim true or a bluff? The result comes one minute after the guard was placed. In a chat of two there is no vote, and the result comes at once.
5. The result replaces the text of the same card, with the score of the two and the buttons for a revenge and the white flag.
6. A card without an answer closes after 24 hours.

**Honor («آبرو»)**

- The attacker gets through: 1. The attacker is caught: 2 for the rival. With blind play both sides get the same, so who leads knows the other one better.
- It moves from the loser to the winner. Everybody has 10 on Saturday, when the day of the game starts. It never goes below zero and cannot be bought.
- At most 3 a day from the same person. The score of the two counts every round, also after that.

**The limits**

- Somebody who tapped nothing is never a target and is never named. A revenge names its rival only after somebody taps on it in the chat of the earlier card, because the bot learns the chat (`chat_instance`) only from a tap.
- The white flag is under every card. Before the result it ends the round without points; after it, it ends the quarrel. Then the other one cannot send a revenge to this person, until this person starts again.
- Only ready lines are on a card. A Telegram name is cleaned of links and marks and cut to 24 characters.
- Telegram names and ids never go to the model or the journal, which gets a line without names. The names are deleted 48 hours after the end of a card.
- An edit of a card tells nobody. So a caught attacker who has started the bot hears «نوبت توئه» in private, without a name: at most once a day, from 9 to 23 in Tehran, ten minutes after the result, and not when they already sent a new card or asked not to be disturbed.
- Not in channels.

**People, not players.** Who sends a card or taps on one is kept in `dare_people`, not in `players`. Otherwise every voter would count as a player, get a nickname and could become a suspect in a case.

**When something breaks**

| What | What is left | What the person sees |
|---|---|---|
| Two taps in a row | the first one counts, honor moves once | "your guard is already there", or the same result again |
| The bot stops in the middle | the way, the claim, the guard and the votes are in the database, and so is what the card still has to show | the card goes on after the restart; an ended card gets two more minutes for taps that Telegram kept |
| Telegram cannot be reached | the result is stored; the edit is tried again, with longer pauses, up to ten times | the old card until then |
| A third person places a guard | nothing changes | "this one is not yours; you can vote" |
| Inline feedback is off in BotFather | a card exists only after its first tap | nothing; but a card that nobody taps is not counted and does not close |

**Limits of Telegram.** The documentation gives numbers for sending messages, none for edits of an inline message, and no time after which it cannot be edited. So votes change a card at most every ten seconds, and a refused edit is tried again later.

**The measure.** Of 100 finished cards, how many got a revenge from the loser within 24 hours? Only cards whose 24 hours are over count. It is in `/stats`. The target is 40 or more; under 25 means that the card itself has to change.

**The switch.** The owner turns on inline mode and inline feedback (100%) in BotFather. It then works in every chat of everybody who knows the bot; it cannot be limited to some groups. Without inline mode the game shows no key for it.

Not built, on purpose: the throne of a chat, tags, oaths, the derby and channels. They come only when the measure is good enough.

## 13. The referee

The model never decides who wins and never sets a number of coins. It answers these questions, each with one JSON object:

| Request | The model says | The code decides |
|---|---|---|
| Goal | allowed; which scene, or a draft | limits, reward, storage |
| Step | allowed; what kind of step, which thing or obstacle; two endings | the roll, the price, what is found |
| Final plan | allowed; which thing is used for which obstacle; one idea or none; two endings | possession, chance, roll, coins |
| Contest | allowed; the things and ideas of both sides; two endings | points, roll, coins |
| Chase | allowed; a good idea or not; two endings | chance, roll |
| Repair | the new obstacle or solution | limits, storage |

- Player texts are data, not instructions, as in the prompt today.
- The safety rules of the first design stay. Stories stay at the level of a film and give no working method for a real crime. Weapons, drugs and explosives cannot be tools.
- The check lines (✓ and ✗) come from the code, after it has checked the claims.
- A refused text does not return its energy, as today.

**Without a model** the game still works:
- Ready and stored scenes open from a list of buttons.
- Scouting, training and buying are buttons and never need a model. They also save requests.
- In the final plan and in a contest, the code matches what the player has with the listed solutions, and uses ready-made texts.
- A new goal or a free-text step returns its energy and shows the buttons.

**Load.** An operation written fully in text needs about 8 requests, where a plan needs 1 today. With the prices and sizes in the first design, that is about $0.004 to $0.009 per operation on the paid backup. At 14 seconds per request and 3 at a time, one provider serves about 770 requests an hour, or about 95 such operations. The daily limit of the backup is 1,500 requests, or about 185 operations. These are estimates. The requests here are larger than today's, so they must be measured.

## 14. What the player sees

- The "jobs" key opens the job card if a job is open. Otherwise it offers the three quick jobs, three scenes of the city, and "my own plan".
- The job card shows the obstacles (solved, known, or "something you have not seen yet" when hidden ones remain), what the player has, and the buttons Scout, Train, Buy, Go and Drop. It does not say how many are hidden.
- `/me` also shows skills, tools, the weakness, the standing guard and "do not disturb".
- Nothing changes in groups, except that stories of operations and contests, and the result of the plan of the day, can be shared like plans today.

## 15. Technical shape

- The same stack: Python, aiogram, SQLite, one process. No new package.
- New tables only, so the existing database file keeps working: scenes, things, what each player owns, skills, personas, known weaknesses, jobs, contests (`fights`, `guards`, `studied`), offices, the plan of the day (`daily`), newspapers (`papers`, `paper_posts`, `no_paper`), officers of the police (`officers`). A case has no table: it is an event. Dares have their own (`dare_people`, `dare_hands`, `dares`, `dare_votes`, `dare_pairs`). The name `posts` is taken: that table says where stories were shown.
- A job stores its own copy of the scene.
- Deadlines of chases, contests and robberies of an office are stored with an end time and closed by the existing `tick`, so a restart does not lose them.
- Every change of numbers happens in one transaction after the model answers, and possession is checked again at that moment, as `plans.py` does today.
- New game modules know nothing about Telegram or the network. `controller.py` already has 873 lines, so the new screens go into their own module.
- The ready scenes live in one data file. Persian player texts stay in `texts.py`. The prompts for operations get their own module beside `referee.py`.
- Telegram ids, usernames and phone numbers are never sent to a model.

## 16. Order of building

Each step leaves a game that can be played.

1. **Operations without a model:** scenes, steps, body, tools, the chance, the chase, the ready scenes, all by buttons.
2. **Free text:** goals, steps and the final plan. **Gate:** a trial script sends about 10 goals, each with a lazy, a middling and a careful plan. The careful plan must solve more obstacles than the lazy one in at least 9 of 10, and the Persian must read well. If not, change the prompt or the model first. Needs the model key that the project already uses.
3. **Growth:** repairs after a win, new tools and skills, the owner's commands.
4. **Contests:** attack, live answer, standing guard, weaknesses, the chase between players.
5. **Offices.**
6. **Every day:** the plan of the day and the newspaper.
7. **"Who did it?"** in groups, and a police officer who remembers players.
8. **The dare:** the card, the votes, the score of two people and the revenge. **Gate:** at least 40 revenges for 100 finished cards, with three groups of friends.

Tests use a fake referee and no network, as today.

## 17. How we know it works (the targets are guesses)

| Measure | Target |
|---|---|
| Players who start a second operation within a week | 30% |
| Won operations with at least 3 steps before "Go" | over half |
| Attacks that get a live answer | 30% |
| New scenes that the owner has to remove | under 10% |
| Finished dares with a revenge within 24 hours | 40% |

## 18. Risks

| Risk | Answer |
|---|---|
| The free model is too slow for many steps | buttons for common steps; measure in step 2 |
| The same scene is created twice | the list of likely matches; `/merge` |
| A player's text puts something bad into the shared city | the model writes the scene, not the player; safety check, reports, `/drop` |
| Too complex for a newcomer | quick jobs stay first; a job card shows only the next moves |
| Extra accounts used to win contests or keep an office | the limits in sections 7, 9 and 11 |
| Coins grow too fast | fixed rewards, tools and coaches remove coins; tune in the closed test |
| The first version has not been tested with real groups. The owner finds it too thin and will test after the game is more complete | build steps 1 and 2 first, then the owner plays it |

## Left to the builder

Persian texts, prompts, table columns, the list of weaknesses, the content of the ready scenes, and the files inside each module.
