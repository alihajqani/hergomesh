# Behavior Report Implementation Plan

**Goal:** a daily PDF for the owner about what players did in the chat and on the page.
**Spec:** `docs/superpowers/specs/2026-12-26-behavior-report-design.md`
**Execution:** inline, test first. No commit until the owner asks.

## Tasks

1. **Record** (`journal.py`, `controller.py`, `web/server.py`, `web/static/app.js`, `bot/telegram.py`;
   `tests/test_tracking.py`): `VIA` context variable written as `via`; `POST /api/seen {what}` with a
   fixed set of names and a limit per minute, kind `page`; `App.bot_blocked(tg_id, blocked)`, kinds
   `block` and `unblock`.
2. **Study** (`behavior.py`; `tests/test_behavior.py`): `study(entries, born, since, until) -> dict`,
   visits split at 30 minutes, the player from `actor` or `by`.
3. **Draw** (`behavior_pdf.py`, `pyproject.toml`): `draw(study) -> bytes`, right to left, no emoji.
4. **Send** (`bot/behavior.py`, `bot/messages.py`, `bot/telegram.py`, `web/server.py`,
   `deploy/telegram-gateway.js`): `Document(chat_id, name, data, caption, url)`, `/behavior [days]`,
   09:00 Tehran about the game day before, marked as sent only after delivery.
5. **Say so** (`texts.PRIVACY`, README).

## Review Focus

- A day with no players: no file by itself, a sentence on command.
- A player who writes only in a group: counted once, under their own number.
- Telegram down at 09:00: sent later, once, with no alarm storm.
- A visit across midnight or across the report's edge: counted once per report, no crash.
- A page that sends any other name, or floods: nothing is written.
