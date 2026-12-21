# Operations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:executing-plans to implement this plan task by task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Steps 1 and 2 of the living city: prepared operations in a shared city, played by buttons and by free text.

**Architecture:** Scenes and things live in SQLite and start from a seed file. `game/operations.py` holds every rule and number, without a model. `game/freetext.py` asks the model what a text means and calls the same rules. `bot/screens.py` shows it, as a mixin of `App`.

**Tech Stack:** as in version 1; no new package.

**Spec:** `docs/superpowers/specs/2026-12-20-living-city-design.md`

## Scope

In: sections 4, 5, 6 (without weaknesses of players), the goal, step, final plan and chase of section 10, section 11, and from section 8 the creation of scenes plus reports, `/scenes` and `/drop`, because player-made scenes need moderation from the first day.

Later plans: repairs after a win and `/merge` (step 3), contests and weaknesses (step 4), offices (step 5). Until step 4, a text with `#nickname` uses the old `submit_plan`.

## Global Constraints

- No install or download, no git commit unless the owner asks.
- Existing database files keep working: new tables only.
- The model never sets a number of coins, a chance or a finding. Telegram ids never go to a model.
- Player texts are Persian in `bot/texts.py`; prompts in `judge.py`; scenes in `game/seeds.py`.
- Time (`now`, `clock`) and dice (`rng`) are passed in.
- Popup text is at most 200 characters; button data at most 64 bytes.

## Review Focus

1. The model claims a tool the player does not have, or one tool for every obstacle: not solved (Task 3).
2. "Go" tapped twice quickly: one roll, one charge (Task 5).
3. The chase ends while the model is still reading the player's answer, or the bot restarts in it: paid once (Tasks 3, 4, 5).
4. Arabic yeh/kaf or a different half-space in a tool's name: the same tool, not a second one (Task 1).
5. A draft with too many or too few obstacles, or a weapon as a tool: trimmed or refused, never a crash (Task 1).

## Files

| File | Responsibility |
|---|---|
| `hergomesh/game/seeds.py` | the ready things and scenes |
| `hergomesh/game/world.py` | scenes and things: seed, check a draft, find, add, hide |
| `hergomesh/game/body.py` | skills and tools of a player |
| `hergomesh/game/operations.py` | jobs: start, scout, get, go, chase |
| `hergomesh/judge.py` | prompts and parsers for operations |
| `hergomesh/game/freetext.py` | a text becomes a goal, a step, a plan or an escape |
| `hergomesh/bot/messages.py` | `Button`, `Send`, `Edit`, `Popup`, `Tap` (moved from `controller.py`) |
| `hergomesh/bot/screens.py` | the job card, gym, shop, results |
| `scripts/try_operations.py` | the gate of step 2 |

Run all tests with `.venv/bin/python -m pytest -q`.

---

### Task 1: The city's scenes and things

**Files:** create `seeds.py`, `world.py`, `tests/test_world.py`; modify `store.py` (tables `things`, `scenes`, `scene_reports`, `bodies`, `skills`, `tools`, `jobs`, `waiting`).

**Produces:**
- `TIERS = {1:(2,0,100), 2:(2,0,240), 3:(3,1,500), 4:(4,1,1000), 5:(5,2,2400)}` (obstacles, hidden, reward); `COSTS = {1:50, 2:100, 3:200, 4:400, 5:800}`
- A card is a dict: `{"title","line","kind","tier","who","obstacles":[{"name","hidden","getaway","solutions":[{"type":"secret","text"} | {"type":"tool"|"helper"|"skill","id","level"}]}]}`
- `seed(store)`, safe to call at every start
- `check_draft(store, draft) -> card`, `ValueError` when it cannot be used
- `add_scene(store, card, player_id, now) -> int`; `scene(store, scene_id)`; `matching(store, text, limit=40) -> rows`
- `thing(store, thing_id)`; `find_thing(store, type, name)`; `add_thing(store, type, name, cost=1, strong=False, vehicle=False) -> int`
- `report_scene(store, scene_id, player_id) -> bool`; `hide_scene(store, scene_id)`

- [x] Tests: seeding twice adds nothing; every seed scene fits its tier, has 2 or 3 solutions for each obstacle, and uses only listed things; `add_thing` with `ي`/`ك` or without the half-space finds the old one; 7 obstacles with tier 4 are cut to 4 with exactly 1 hidden; 3 obstacles with tier 5 become tier 3; one obstacle, one solution, or a weapon raises `ValueError`; links are removed from a draft; the third report hides a scene, and `matching` no longer returns it.
- [x] Run them, see them fail, write the code, run `tests/test_world.py` to green.

### Task 2: Body

**Files:** create `body.py`, `tests/test_body.py`.

**Produces:**
- `ensure(store, player_id, rng)`: once per player, 3 points over زور، نفس، رزمی, at most 2 each
- `level(store, player_id, thing_id) -> int`; `skills(store, player_id) -> rows`; `tools(store, player_id) -> rows`
- `train(store, player_id, thing_id, now) -> Training(level, progress, raised)`: 1 energy, once in 20 hours, 3 trainings for a level, progress lost after 3 days without training, level at most 5
- `coach(store, player_id, thing_id, now) -> int`: 400 × the next level, once every 3 days
- `give_tool(store, player_id, thing_id)`; `use_tools(store, player_id, ids, lost)`: simple tools last 1 operation, strong ones 3, and a lost operation takes them

- [x] Tests for each rule above with its numbers, and the refusals `trained`, `top_level`, `coached`, `no_coins`, `no_energy`, which cost nothing.
- [x] Red, code, green.

### Task 3: Operations

**Files:** create `operations.py`, `tests/test_operations.py`.

**Consumes:** Tasks 1 and 2.

**Produces:**
- `current(store, player_id, now) -> Job | None` (`Job`: `id, player_id, scene_id, state, ends_at, card, seen, found, hints, helpers, steps, chase`)
- `start(store, player_id, scene_id, now) -> Job` (1 energy); `drop(store, player_id, now)`
- `scout(store, player_id, now, rng, obstacle=None) -> Step(ok, what, text, roll, need, jailed)`
- `buy(store, player_id, thing_id, now)`; `grab(store, player_id, thing_id, now, rng) -> Step`
- `shelf(store, job) -> rows`: what the shop offers, with decoys, the same list each time
- `have(store, job) -> dict[ref, dict]`: refs are `t<id>` and `s<obstacle>.<solution>`
- `listed(store, job) -> dict[obstacle, ref]`: the best claims by hand
- `chance(solved_halves, obstacles) -> int`
- `go(store, player_id, claims, idea, endings, kind_layer, now, rng) -> Result`
- `flee(store, job_id, idea, endings, layer, now, rng) -> Result`; `overdue(store, now) -> rows`

- [x] Tests: `chance` gives 5, 25, 45, 65, 85 for 4 obstacles and 30, 55, 85 for 3; scouting finds a hidden obstacle, then a secret, then a hint, and refuses without cost when nothing is left; a claim for a thing the player lacks, a skill below its level, or an unlisted thing used a second time is not solved; an idea counts half and once; a win with all solved pays 1000 for tier 4 at once; a win with one unsolved opens a chase of 600 seconds; being caught pays half and means jail; `flee` twice pays once; a lost operation keeps the job and the findings and takes the tools; a 20 doubles only with half the obstacles solved; the same scene is refused for 7 days after a win; a job ends after 7 days; a second job is refused.
- [x] Red, code, green.

### Task 4: Free text

**Files:** create `judge.py`, `freetext.py`, `tests/test_judge.py`, `tests/test_freetext.py`; modify `referee.py` (`Referee.ask(prompt, facts, parse, max_tokens) -> (data, layer) | None`), `tests/fakes.py` (`FakeReferee.ask` runs the real parser on queued answers; an empty queue means no model).

**Produces:** `goal`, `step`, `final`, `escape`, each `async (store, referee, player_id, text, clock, rng) -> Reply(status, ...)` with status `started`, `stepped`, `done`, `chat`, `rejected`, `no_model` or `interrupted`. Energy is taken with the result, in one transaction, so a crash or restart costs the player nothing.

- [x] Tests: a known scene is picked by number; a draft is stored and started; a fourth new scene in a day is refused; "hello" is free 5 times a day; buying by text pays the price of the stored tool, not one the player wrote; a new tool joins the list; a final plan is checked against what the player has; without a model a goal costs nothing and a final plan uses the listed solutions; a player jailed meanwhile pays nothing; two texts at once give `busy`.
- [x] Red, code, green.

### Task 5: Screens

**Files:** create `messages.py`, `screens.py`, `tests/test_screens.py`; modify `controller.py`, `texts.py`, `stats.py`, `telegram.py` (imports only), and the version 1 tests that used `/plan` without a target.

**Produces:** buttons `scene:<id>`, `card`, `scout`, `gym`, `train:<id>`, `coach:<id>`, `shop`, `item:<id>`, `buy:<id>`, `grab:<id>`, `go`, `went`, `run`, `drop`, `flag:<id>`, private only. Owner commands `/scenes` and `/drop <number>`. `tick` ends overdue chases.

- [x] Tests: a whole operation by buttons, from the jobs key to the coins; a whole operation by text; plain text goes to the chase, then the job, then a new goal; the card never tells how many obstacles are hidden; "went" tapped twice rolls once; an overdue chase is ended by `tick` and also after a restart; a reported scene reaches the owner; `/stats` shows operations.
- [x] Red, code, green, then the whole suite.

### Task 6: The gate

**Files:** create `scripts/try_operations.py`, `tests/test_try_operations.py`; update `README.md`.

- [x] 10 goals from the seed scenes, each with a lazy, a middling and a careful plan, sent to the real model. It prints the solved obstacles and the texts. Passed: careful beats lazy in at least 9 of 10.
- [x] Also 5 goals that no scene covers: each must give a usable draft or be refused on purpose.
- [x] Run it with the key in `.env` and report the numbers as they are.
