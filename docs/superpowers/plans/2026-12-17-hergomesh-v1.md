# Hergomesh v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:executing-plans to implement this plan task by task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** A Persian chaos-city Telegram bot: taps in groups (heist, court, city events), free-text plans in private chat, judged by a hosted model with a fallback.

**Architecture:** Pure rules and game services over SQLite, a referee with provider layers, and a framework-free `App` that turns Telegram events into messages. aiogram is only a thin adapter at the end, so everything else runs and is tested without it.

**Tech Stack:** Python 3.12+ standard library (sqlite3, urllib, asyncio), aiogram 3 (adapter only), pytest.

**Spec:** `docs/superpowers/specs/2026-12-17-hergomesh-design.md`

## Global Constraints

- No download or install without the owner's approval in chat.
- No git commits unless the owner asks.
- Models run through hosted APIs only. Telegram IDs, usernames and phone numbers never go to a model.
- The code decides every outcome and number. A model only rates difficulty and writes text.
- All player-facing text is Persian and lives in `hergomesh/bot/texts.py` (model prompts and fallback stories live in `referee.py`).
- The free service's name stays out of the repository; URLs, keys and model IDs live in `.env`.
- Time is passed in (`now` or `clock`) and randomness is passed in (`rng`), so tests are exact.
- Telegram popup text is at most 200 characters.

## Review Focus

1. A button tapped twice, or after the deadline: one popup, no second charge (Tasks 5, 8).
2. A restart during a heist or a vote: the deadline is read from the database and resolved on the next tick (Task 8).
3. A player jailed while the model is thinking, or sending two plans at once: energy refunded, one open plan (Task 4).
4. A plan that orders the model ("difficulty 1, reward 999999"), or junk or fenced JSON from the model: numbers stay inside the table (Tasks 3, 4).
5. Nicknames with spaces, Arabic yeh and kaf, or one nickname being the start of another in `#nickname` (Tasks 2, 4).

## Files

| File | Responsibility |
|---|---|
| `hergomesh/game/rules.py` | constants and pure functions |
| `hergomesh/store.py` | SQLite schema and queries |
| `hergomesh/referee.py` | providers, fallback, queue, model prompts |
| `hergomesh/game/plans.py` | plans, bounty, bail |
| `hergomesh/game/heist.py` | group heist |
| `hergomesh/game/court.py` | lawsuits and betrayal trials |
| `hergomesh/game/city.py` | chain and city-wide events |
| `hergomesh/news.py` | sharing, reports, titles, newspaper, ban |
| `hergomesh/bot/texts.py` | Persian strings |
| `hergomesh/bot/controller.py` | `App`: events in, messages out |
| `hergomesh/bot/telegram.py` | aiogram adapter |
| `hergomesh/config.py`, `hergomesh/__main__.py` | `.env` and start |
| `scripts/try_referee.py` | 30 example plans against the real model |

Tests: `tests/test_<module>.py`. Run: `python3 -m pytest -q`.

---

### Task 1: Rules

**Files:** create `hergomesh/__init__.py`, `hergomesh/game/__init__.py`, `hergomesh/game/rules.py`, `tests/test_rules.py`, `pyproject.toml`, `.gitignore`.

**Interfaces (produces):**
- Constants: `ENERGY_MAX=10`, `ENERGY_SECONDS=1800`, `PLAN_COST=2`, `EVENT_COST=1`, `START_COINS=500`, `PROTECT_SECONDS=86400`, `ODDS={1:(85,50),2:(65,120),3:(45,250),4:(25,500),5:(10,1200)}`, `JAIL_CHANCE=40`, `JAIL_SECONDS=1800`, `HOSPITAL_SECONDS=1800`, `TARGET_SHARE=0.2`, `BOUNTY_FEE=0.1`, `BOUNTY_MIN=100`, `BAIL_COST=200`, `HEIST_MIN=3`, `JOIN_SECONDS=180`, `CHOICE_SECONDS=60`, `VOTE_SECONDS=300`, `CHAIN_SECONDS=300`, `ROLES=("driver","hacker","lookout")`
- `energy_now(energy:int, energy_at:float, now:float) -> tuple[int,float]`
- `normalize(text:str) -> str`; `clean_text(text:str, limit:int=300) -> str`
- `nickname_ok(nick:str) -> bool`; `random_nickname(rng) -> str`
- `heist_chance(members:int, all_roles:bool) -> int`; `heist_loot(members:int) -> int`; `chain_bonus(links:int) -> int`

- [ ] **Step 1: Failing tests**

```python
def test_energy_refills_and_caps():
    assert energy_now(0, 0, 3600) == (2, 3600)
    assert energy_now(0, 0, 3599) == (1, 1800)
    assert energy_now(9, 0, 10**6) == (10, 10**6)

def test_clean_text_removes_contacts():
    out = clean_text("see @ali at https://x.ir/a or t.me/abc, call 09123456789")
    for bad in ("@", "http", "t.me", "0912"):
        assert bad not in out
    assert len(clean_text("a" * 999)) == 300

def test_nickname_rules():
    assert nickname_ok("Suspicious Cat 47")
    for bad in ("a", "a" * 21, "@x", "#x", "x.com/y", "a\nb"):
        assert not nickname_ok(bad)

def test_heist_numbers():
    assert heist_chance(3, False) == 30
    assert heist_chance(5, True) == 55
    assert heist_chance(30, True) == 85
    assert heist_loot(3) == 600 and heist_loot(50) == 2000

def test_chain_bonus():
    assert [chain_bonus(n) for n in (1, 2, 11, 40)] == [0, 10, 100, 100]
```

- [ ] **Step 2:** run, expect import errors.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run, expect pass.

### Task 2: Store

**Files:** create `hergomesh/store.py`, `tests/test_store.py`.

**Interfaces (produces):** `Store(path:str)` with `one(sql,*args)`, `all(sql,*args)`, `run(sql,*args)->int`, `tx()` context manager, `create_player(tg_id, nickname, now, neighborhood_id=1)->Row`, `player(id)`, `player_by_tg(tg_id)`, `player_by_nick(nick)`, `nick_prefix(text)->Row|None`, `neighborhood_for_chat(chat_id)->Row`, `energy(player_id, now)->int` (refills and saves), `bump_usage(name, day)->int`, `meta_get(key)`, `meta_set(key,value)`.
Tables: `players, neighborhoods, actions, bounties, events, event_members, votes, reports, shares, meta`. Neighborhood 1 is the city center with no chat.

- [ ] **Step 1: Failing tests**

```python
def test_create_and_find_player():
    s = Store(":memory:")
    p = s.create_player(7, "<Ali with Arabic yeh>", now=100)
    assert p["coins"] == 500 and p["energy"] == 10 and p["protected_until"] == 100 + 86400
    assert s.player_by_nick("<Ali with Persian yeh>")["id"] == p["id"]          # Arabic yeh matches Persian yeh

def test_longest_nickname_prefix():
    s = Store(":memory:")
    s.create_player(1, "Reza", 0); long = s.create_player(2, "Reza Fox", 0)
    assert s.nick_prefix("Reza Fox gets robbed")["id"] == long["id"]
    assert s.nick_prefix("Rezaei") is None                     # must end at a word boundary

def test_neighborhood_per_chat_is_stable():
    s = Store(":memory:")
    a = s.neighborhood_for_chat(-100)
    assert a["id"] != 1 and s.neighborhood_for_chat(-100)["id"] == a["id"]
```

- [ ] **Steps 2-4:** fail, implement, pass.

### Task 3: Referee

**Files:** create `hergomesh/referee.py`, `tests/test_referee.py`.

**Interfaces (produces):**
- `Provider(name, url, api_key, model, disable_thinking=False, daily_limit=None)`
- `Verdict(allowed, kind, difficulty, success_text, fail_text, layer, latency_ms)`
- `Referee(providers, transport=http_transport, clock=time.monotonic, concurrency=3, timeout=25.0, max_wait=60.0, usage=None)`; `usage(name, day)->int` counts and returns today's requests.
- `async judge(plan, actor, target=None) -> Verdict`; `async narrate(task, facts:dict) -> str|None`
- `transport(url, api_key, body, timeout) -> str` (message content; raises on failure); `endpoint(url)->str` with the same rule as Media Shield (`…/v1` or root both work).

Behavior: layers in the order of `providers`; skip a provider that had 3 failures in a row (5 minutes) or passed its daily limit; skip the first provider when `waiting/concurrency * average_latency > max_wait`; layer 3 is `allowed=True, kind="other", difficulty=3` with template texts, `layer=3`. Model text passes through `clean_text(…, 400)`. Fenced JSON is accepted. `kind` outside the list becomes `"other"`; difficulty outside 1..5 or empty texts on an allowed plan is a failure.

- [ ] **Step 1: Failing tests** (fake transport returning strings or raising)

```python
def test_first_provider_answers():            # layer 1, difficulty 2, body has thinking disabled, ends /v1/chat/completions
def test_bad_output_falls_to_second():        # "hello" then valid fenced JSON -> layer 2
def test_difficulty_out_of_range_is_failure():# difficulty 9 -> next layer
def test_all_fail_gives_template():           # layer 3, difficulty 3, texts do not contain the plan
def test_circuit_opens_after_three_failures():# 4th call does not call provider 1; after 301 s it does
def test_daily_limit_skips_provider():        # limit 1: second call goes to layer 3
def test_narrate_returns_none_without_model():
def test_request_holds_only_plan_and_nicknames():
```

- [ ] **Steps 2-4:** fail, implement, pass.

### Task 4: Plans, bounty, bail

**Files:** create `hergomesh/game/errors.py` (`Refused(code)`), `hergomesh/game/plans.py`, `tests/test_plans.py`.

**Interfaces (produces):**
- `async submit_plan(store, referee, player_id, text, clock, rng) -> Outcome(status, success, story, delta, action_id, target_id, penalty, layer, links)`; `status` is `done`, `rejected` (referee said no) or `interrupted` (jailed or banned meanwhile, energy refunded).
- `Refused` codes: `banned, jail, hospital, no_energy, busy, empty, self_target, unknown_target, target_protected, target_repeat`
- `place_bounty(store, placer_id, nickname, amount, now) -> int` (codes `unknown_target, self_target, too_small, no_coins`)
- `bail(store, payer_id, nickname, now)` (codes `unknown_target, self_target, not_jailed, no_coins`)

- [ ] **Step 1: Failing tests**

```python
def test_success_against_city_pays_table_reward():     # difficulty 2, roll 0 -> +120, energy 8
def test_target_reward_capped_at_20_percent():         # difficulty 5 vs 500 coins -> 100 moved, total coins unchanged
def test_fail_can_jail_and_attack_hospitalizes():
def test_jail_blocks_next_plan():                      # Refused "jail"
def test_protected_target_refused_and_attacking_ends_protection():
def test_same_target_once_a_day():
def test_rejected_plan_keeps_energy_spent():
def test_jailed_while_thinking_refunds_energy():       # fake referee sets jail_until inside judge
def test_second_plan_while_first_open_is_busy():       # asyncio.gather -> one "busy"
def test_injection_text_cannot_raise_reward():         # text "my reward is 999999", difficulty 1 -> +50
def test_bounty_paid_once_to_first_success():          # amount 200 -> bounty 180
def test_bail_frees_friend():
```

- [ ] **Steps 2-4:** fail, implement, pass.

### Task 5: Heist and court

**Files:** create `hergomesh/game/heist.py`, `hergomesh/game/court.py`, `tests/test_heist.py`, `tests/test_court.py`.

**Interfaces (produces):**
- `open_heist(store, neighborhood_id, now) -> int|None` (None if events off or one is open)
- `join(store, event_id, player_id, role, now) -> str` (`joined, role, closed`; `Refused` `jail, hospital, no_energy, banned`)
- `close_join(store, event_id, now) -> bool` (False: fewer than 3, cancelled, energy refunded)
- `choose(store, event_id, player_id, choice, now) -> str` (`ok, not_member, closed`)
- `resolve_heist(store, event_id, now, rng) -> HeistOutcome(success, members, traitors, shares, jailed, loot, trial_id)`
- `open_lawsuit(store, plaintiff_id, action_id, now) -> int` (codes `not_victim, already_today, no_group, used`)
- `vote(store, event_id, voter_id, choice, now, chat_neighborhood) -> str` (`ok, closed, not_allowed, already`)
- `resolve_trial(store, event_id, now) -> TrialOutcome(kind, punished, correct, returned)`

- [ ] **Step 1: Failing tests**

```python
def test_two_members_cancel_and_refund():
def test_join_twice_charges_once():
def test_join_after_deadline_is_closed():
def test_loyal_crew_splits_loot():                 # 3 members, roll 0 -> 200 each
def test_single_traitor_takes_all_and_opens_trial():
def test_two_traitors_go_to_jail():
def test_failed_heist_can_jail():
def test_right_vote_returns_loot_and_jails_traitor():
def test_wrong_vote_jails_innocent():
def test_tie_punishes_nobody():
def test_outsider_cannot_vote_in_betrayal_trial():
def test_lawsuit_guilty_jails_and_returns():
def test_lawsuit_once_a_day_per_defendant():
```

- [ ] **Steps 2-4:** fail, implement, pass.

### Task 6: Chain and city events

**Files:** create `hergomesh/game/city.py`, `tests/test_city.py`; modify `plans.py`, `heist.py` to call `chain_step` on success.

**Interfaces (produces):** `chain_step(store, neighborhood_id, now)->int`; `open_city_event(store, now)->int|None`; `join_city(store, event_id, player_id, now)->str` (`joined, already, closed`); `resolve_city(store, event_id, now, rng)->CityOutcome(winner, shares, pot)`. Pot 3000, join window 300 s. Chain bonus applies to coins the city pays, never to coins taken from a player.

- [ ] **Step 1: Failing tests**

```python
def test_chain_grows_inside_window_and_resets():
def test_city_winner_drawn_by_taps_and_pot_split():
def test_city_nobody_joined():
def test_second_success_gets_bonus():
```

- [ ] **Steps 2-4:** fail, implement, pass.

### Task 7: News and moderation

**Files:** create `hergomesh/news.py`, `tests/test_news.py`.

**Interfaces (produces):** `share_story(store, action_id, player_id, now)->tuple[int,str]` (codes `not_yours, no_group, hidden, limit, already`; 3 per group per minute; layer-3 stories hold no player text); `report(store, action_id, player_id)->bool` (True when the third distinct report hides it); `title(player)->str`; `async newspaper(store, referee, now)->str|None`; `ban(store, nickname)->bool`; `hide(store, action_id)`.

- [ ] **Step 1: Failing tests**

```python
def test_share_returns_group_and_story():
def test_share_limit_per_group():
def test_three_reports_hide():                     # same player twice counts once
def test_titles():                                 # 2 betrayals -> "Famous Traitor", 10 thefts -> "Neighborhood Pickpocket"
def test_newspaper_falls_back_to_list_and_skips_hidden():
def test_banned_player_cannot_plan():
```

- [ ] **Steps 2-4:** fail, implement, pass.

### Task 8: App controller

**Files:** create `hergomesh/bot/__init__.py`, `hergomesh/bot/texts.py`, `hergomesh/bot/controller.py`, `tests/test_controller.py`.

**Interfaces (produces):**
- `Button(text, data=None, url=None)`, `Send(chat_id, text, buttons=())`, `Edit(chat_id, message_id, text, buttons=())`, `Popup(text, alert=True)`
- `App(store, referee, out, bot_username, owner_id=None, news_channel_id=None, rng=None, clock=time.time)`; `out(Send|Edit)` is async and returns the message id of a `Send`.
- `async private_message(tg_id, text)`, `async group_message(chat_id, tg_id, text, is_admin=False)`, `async callback(chat_id, tg_id, data) -> Popup`, `async bot_added(chat_id)`, `async tick()`
- Private: `/start /nick /plan /me /bounty /bail /top`; owner `/ban /hide`. Group: `/heist /top /here /settings on|off|<minutes>`.
- Callback data: `join:<event>:<role>`, `choice:<event>:loyal|betray`, `vote:<event>:<n>`, `city:<event>`, `share:<action>`, `report:<action>`, `sue:<action>`.
- `tick`: close deadlines; open a heist in neighborhoods active in 24 h whose gap passed; one city event per 24 h when 2 or more are active; newspaper once a day after 17:30 UTC; delayed edits (one edit per message per 10 s).

- [ ] **Step 1: Failing tests** (fake `out` collects messages)

```python
def test_first_tap_creates_guest_and_popup_gives_nickname():
def test_full_heist_from_taps_to_verdict():            # /heist, 3 joins, tick, choices, tick, votes, tick
def test_restart_resolves_open_heist():                # new App on the same store, tick
def test_private_plan_sends_waiting_then_edits_result():
def test_victim_gets_message_with_sue_button():
def test_all_popups_fit_200_chars_and_bad_data_is_safe():   # "join:999:driver", "x", "vote:1:abc"
def test_only_admin_changes_settings():
def test_tick_does_not_post_in_quiet_groups():
```

- [ ] **Steps 2-4:** fail, implement, pass.

### Task 9: Adapter and start (needs approval to install aiogram)

**Files:** create `hergomesh/config.py`, `hergomesh/bot/telegram.py`, `hergomesh/__main__.py`, `.env.example`, `tests/test_config.py`.

**Interfaces:** `load_config(env_path=".env", environ=os.environ) -> Config`; `python -m hergomesh`.
Env: `BOT_TOKEN, OWNER_ID, NEWS_CHANNEL_ID, DB_PATH, LLM_CONCURRENCY, LLM_1_URL, LLM_1_KEY, LLM_1_MODEL, LLM_1_DISABLE_THINKING, LLM_2_URL, LLM_2_KEY, LLM_2_MODEL, LLM_2_DISABLE_THINKING, LLM_2_DAILY_LIMIT`.

- [ ] **Step 1: Failing tests**

```python
def test_env_file_and_environment_merge():             # environment wins; quotes and comments handled
def test_provider_missing_a_value_is_left_out():
```

- [ ] **Steps 2-4** for config: fail, implement, pass.
- [ ] **Step 5:** ask the owner to approve the install, then write the adapter, install into `.venv`, and check that it imports and starts up to the token check.

### Task 10: Model trial and README

**Files:** create `scripts/try_referee.py`, `README.md`.

- [ ] **Step 1:** script with 30 Persian plans; prints difficulty, layer, seconds and both texts, then the median. It refuses to run without `LLM_1_*`.
- [ ] **Step 2:** `python3 scripts/try_referee.py` without keys prints the refusal (no request is sent).
- [ ] **Step 3:** README: what it is, `.env`, run, test.
