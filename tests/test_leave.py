"""A player who deletes the account: what goes, what the city keeps, and what others notice."""

import threading
import json

import pytest

from hergomesh import paper
from hergomesh.bot import texts as words
from hergomesh.bot.messages import Card, Edit, Send
from hergomesh.game import dares, fights, heist, leave, offices, plans, whodunit
from hergomesh.game.errors import Refused
from hergomesh.journal import Journal
from test_controller import DAY, GROUP, Town

NICK = "پلنگ صورتی"
ME, FRIEND, THIRD = 111_222_333, 2, 3
START = 20_810 * DAY + 40_000.0


@pytest.fixture
def town(tmp_path):
    town = Town(start=START, journal=Journal(tmp_path / "logs", clock=lambda: town.now))
    for tg_id in (ME, FRIEND, THIRD):
        town.group(tg_id, "/here")
        town.dm(tg_id, "/start")
    town.dm(ME, f"/nick {NICK}")
    town.store.run("UPDATE players SET protected_until=0, coins=2000")
    return town


def pid(town, tg_id):
    return town.player(tg_id)["id"]


def go(town, tg_id=ME):
    """The three taps of somebody who leaves."""
    town.dm(tg_id, "/forget")
    return town.tap(tg_id, "leaveyes", chat=tg_id, message_id=77)


def everything(town):
    """Every value of every table, as one text."""
    tables = [row[0] for row in town.store.all("SELECT name FROM sqlite_master WHERE type='table'")]
    values = [str(value) for table in tables for row in town.store.all(f"SELECT * FROM {table}") for value in tuple(row)]
    return "\n".join(values + [v.encode().decode("unicode_escape") for v in values if "\\u06" in v])


def a_full_life(town):
    """Something in as many tables as one person can reach."""
    store, me, friend = town.store, pid(town, ME), pid(town, FRIEND)
    town.referee.story = f"{NICK} با دمپایی فرار کرد."
    town.referee.verdict.success_text = town.referee.verdict.fail_text = f"{NICK} رفت تو دیوار."
    town.job(ME)
    town.dm(ME, "/missions")
    town.dm(ME, "/daily")
    town.tap(ME, f"pick:{int(town.now // DAY)}:0", chat=ME)
    town.dm(ME, "/plan")
    town.tap(ME, f"scene:{store.one('SELECT MIN(id) FROM scenes')[0]}", chat=ME)
    plans.place_bounty(store, me, town.player(FRIEND)["nickname"], 100, town.now)
    plans.place_bounty(store, friend, NICK, 300, town.now)
    office = next(row for row in offices.listed(store, town.player(ME)["neighborhood_id"], town.now))
    offices.take(store, me, office[0], town.now)
    store.run("INSERT INTO actions(player_id, target_id, kind, success, delta, story, layer, created_at)"
              " VALUES(?,?,'theft',1,50,?,1,?)", friend, me, f"جیب {NICK} خالی شد. {NICK}‌ها گریه کردن.", town.now)
    assert paper.make(store, town.now)
    data = json.loads(store.one("SELECT data FROM papers")["data"]) | {"stories": [], "told": f"تیتر: {NICK} لخت شد"}
    store.run("UPDATE papers SET done=1, data=?", json.dumps(data, ensure_ascii=False))
    store.new_event("trial", 2, "done", 0, town.now, {"over": f"{NICK} زندانیه"})
    fights.learn(store, friend, me)
    hand = dares.offer(store, ME, "Nastaran", "group", None, town.now)
    card = dares.played(store, "inline-1", hand.token, 0, town.now)
    dares.place(store, card, FRIEND, "Ali", "door", town.now)
    dares.close(store, card, town.now + 60)
    town.tick(after=61)


# ---- what is left

def test_nothing_that_tells_who_it_was_stays_in_the_database(town):
    a_full_life(town)
    before = everything(town)
    assert NICK in before and "Nastaran" in before and str(ME) in before
    go(town)
    town.tick(after=3)
    after = everything(town)
    assert NICK not in after.replace(f"{NICK}‌ها", "") and "Nastaran" not in after
    town.tick(after=leave.WAIT)
    assert str(ME) not in everything(town)


def test_the_journal_forgets_too_and_keeps_the_others(town, tmp_path):
    first = town.player(ME)["nickname"]
    town.dm(FRIEND, "/top")
    town.app.journal.write("bot", f"خبر داغ:\n{NICK} لخت شد", actor="گروه")  # at the start of a line
    town.dm(ME, "/nick گرگ تنها")
    town.dm(ME, "رمز کمدم ۱۲۳۴ ه")
    town.dm(FRIEND, "/top")
    town.app.journal.write("model", task="گزارش ساعتی", asked=f"━━ بازیکن ۱ «{NICK}»\nرمز کمدم", answer="x")
    go(town)
    town.tick(after=3)
    left = "".join(file.read_text(encoding="utf-8") for file in (tmp_path / "logs").iterdir())
    assert "رمز کمدم" not in left and "گرگ تنها" not in left
    assert first == NICK and NICK not in left  # the name from before
    assert "/top" in left and f"۱. {words.SOMEONE}: " in left and [json.loads(line) for line in left.splitlines()]
    assert [file.suffix for file in (tmp_path / "logs").iterdir()] == [".jsonl"]


def test_the_game_goes_on_writing_while_the_journal_forgets(town, tmp_path, monkeypatch):
    """Every message writes a line. On 2026-12-25 the load script found that all of them waited until
    the whole file of the day had been cleaned."""
    from hergomesh import journal as module
    book = module.Journal(tmp_path, clock=lambda: town.now)
    mine, other = module.known_as(5) + "سعید»", module.known_as(6) + "مینا»"
    for number in range(3):
        book.write("message", f"line {number}", actor=mine)
        book.write("message", f"سعید line {number}", actor=other)
    waited, real = [], module.named

    class Slow:
        """The pattern, while the game writes two more lines at its first use."""
        def __init__(self, names):
            self.pattern = real(names)

        def sub(self, *args):
            if not waited:
                game = threading.Thread(target=lambda: (book.write("message", "سعید later", actor=other),
                                                        book.write("message", "mine later", actor=mine)), daemon=True)
                game.start()
                game.join(2)
                waited.append(game.is_alive())
            return self.pattern.sub(*args)

    monkeypatch.setattr(module, "named", Slow)
    book.forget(5, "یکی")
    assert waited == [False]
    kept = [entry["text"] for entry in book.read(town.now - 1, town.now + 1)]
    assert kept == ["یکی line 0", "یکی line 1", "یکی line 2", "یکی later"]


def test_forgetting_leaves_the_processor_to_the_game(town, tmp_path, monkeypatch):
    """Python runs one thread at a time, and every query of the game gives its turn away. A thread that
    never rests made a hundred queries take 600 ms in place of 0.6 (2026-12-25)."""
    from hergomesh import journal as module
    book = module.Journal(tmp_path / "long", clock=lambda: town.now)
    book.write("message", "x", actor=module.known_as(5) + "سعید»")
    book.write("message", "سعید", actor=module.known_as(6) + "مینا»")
    path = next((tmp_path / "long").iterdir())
    first, other = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text(first + other * 1000, encoding="utf-8")
    work, real = [0], module.named

    class Counting:
        def __init__(self, names):
            self.pattern = real(names)

        def sub(self, *args):
            work[-1] += 1
            return self.pattern.sub(*args)

    monkeypatch.setattr(module, "named", Counting)
    monkeypatch.setattr(module.time, "sleep", lambda seconds: work.append(0) if seconds > 0 else None)
    book.forget(5, "یکی")
    assert sum(work) >= 1000 and max(work) <= 200
    assert "سعید" not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("mark", ["\u2028", "\u2029", "\x85"])
def test_a_strange_line_break_in_a_message_leaves_nothing_behind(town, tmp_path, mark):
    book = Journal(tmp_path / "strange", clock=lambda: town.now)
    book.write("message", f"سلام{mark}رمز کمدم", actor="بازیکن ۵ «سعید»")
    book.write("message", f"سلام{mark}خوبی", actor="بازیکن ۶ «مینا»")
    assert [entry["text"] for entry in book.read(town.now - 1, town.now + 1)][1:] == [f"سلام{mark}خوبی"]
    book.forget(5, "یکی")
    assert [entry["text"] for entry in book.read(town.now - 1, town.now + 1)] == [f"سلام{mark}خوبی"]
    assert "رمز" not in "".join(file.read_text(encoding="utf-8") for file in (tmp_path / "strange").iterdir())


@pytest.mark.parametrize("nick", ["thief", "theft", "kind", "open", "سا", 'مم"د'])
def test_no_nickname_can_damage_what_the_game_remembers(town, tmp_path, nick):
    """Names are free text, so one may be a word of the program or a part of a longer word."""
    store, other = town.store, town.player(FRIEND)["id"]
    store.run("UPDATE players SET nickname=? WHERE tg_id=?", nick, ME)
    data = {"thief": other, "kind": "theft", "type": "open", "title": "ساعت‌فروشی", "line": f"به {nick} نگو"}
    after = data | {"line": f"به {words.SOMEONE} نگو"}
    event = store.new_event("case", 1, "done", 0, town.now, data)
    job = store.run("INSERT INTO jobs(player_id, scene_id, state, ends_at, data, created_at)"
                    " VALUES(?, 1, 'done', 0, ?, 0)", other, json.dumps(data, ensure_ascii=False)).lastrowid
    town.dm(ME, "/me")  # the journal learns the name
    town.app.journal.write("theft", f"{nick}: ساعت", actor="گروه", task="open")
    leave.go(store, town.player(ME)["id"], town.now, "ghost", words.SOMEONE)
    town.app.journal.forget(town.player(ME)["id"], words.SOMEONE)
    assert store.event_data(event) == after
    assert json.loads(store.one("SELECT data FROM jobs WHERE id=?", job)[0]) == after
    last = town.app.journal.read(0, town.now + 1)[-1]
    assert (last["kind"], last["text"], last["task"]) == ("theft", f"{words.SOMEONE}: ساعت", "open")


def test_a_short_name_inside_longer_words_costs_nothing(town):
    """"سا" is in "ساعت" too. Only stories that name the player are written again."""
    town.dm(ME, "/nick سا")
    other = town.player(FRIEND)["id"]
    for story in ["ساعت رو کش رفت"] * 50 + ["سا رو لخت کرد"]:
        town.store.run("INSERT INTO actions(player_id, kind, success, delta, story, layer, created_at)"
                       " VALUES(?, 'theft', 1, 5, ?, 1, 0)", other, story)
    asked = []
    town.store.db.set_trace_callback(asked.append)
    go(town)
    town.store.db.set_trace_callback(None)
    assert sum(sql.startswith("UPDATE actions SET story=") for sql in asked) == 1
    stories = [row[0] for row in town.store.all("SELECT story FROM actions WHERE player_id=? AND delta=5", other)]
    assert stories.count("ساعت رو کش رفت") == 50 and f"{words.SOMEONE} رو لخت کرد" in stories


def test_every_table_with_a_person_has_a_decision(town):
    """A new table or column that points at a player must be added to `leave`."""
    people = {"player_id", "tg_id", "target_id", "placer_id", "claimed_by", "voter_id", "attacker_id", "holder_id",
              "person_id", "defender_id", "a_id", "b_id", "flag_id"}
    found = {table for (table,) in town.store.all("SELECT name FROM sqlite_master WHERE type='table'")
             if people & {column[1] for column in town.store.all(f"PRAGMA table_info({table})")}}
    dare = {"dare_people", "dare_hands", "dares", "dare_votes", "dare_pairs"}
    assert found - dare == set(leave.OWN) | set(leave.KEPT) | {"players", "gone"}


def test_the_city_goes_on_without_the_name(town):
    a_full_life(town)
    me = pid(town, ME)
    go(town)
    assert town.store.player(me)["banned"] and town.store.player(me)["coins"] == 0
    story = town.store.one("SELECT story FROM actions WHERE player_id=?", pid(town, FRIEND))["story"]
    assert story.startswith(f"جیب {words.SOMEONE} خالی شد.")  # the story of the friend stays, without the name
    for text in ("/top", "/people", "/paper", "/me", "/case"):
        town.sent.clear()
        town.dm(FRIEND, text)
        assert town.sent and NICK not in town.sent[-1].text
    assert town.app._top()


def test_who_put_coins_on_the_head_gets_them_back_and_hears_it(town):
    a_full_life(town)
    coins = town.player(FRIEND)["coins"]
    value = town.store.one("SELECT amount FROM bounties WHERE placer_id=?", pid(town, FRIEND))[0]
    town.sent.clear()
    go(town)
    assert town.player(FRIEND)["coins"] == coins + value
    assert [m.text for m in town.sent if m.chat_id == FRIEND] == [words.BOUNTY_BACK.format(words.fa(value))]
    assert not town.store.one("SELECT 1 FROM bounties WHERE target_id=? AND claimed_by IS NULL", pid(town, ME))


def test_the_office_is_free_for_the_next_one(town):
    a_full_life(town)
    hood = town.player(ME)["neighborhood_id"]
    go(town)
    assert not any(holder for *_, holder in offices.listed(town.store, hood, town.now))


def test_own_stories_disappear_from_the_group(town):
    town.job(ME)
    action = town.store.one("SELECT id FROM actions")["id"]
    town.tap(ME, f"share:{action}", chat=ME)
    [post] = town.store.all("SELECT * FROM posts")
    go(town)
    town.sent.clear()
    edits = town.tick(after=3)
    assert [(m.chat_id, m.message_id, m.text) for m in edits if isinstance(m, Edit)] == [
        (GROUP, post["message_id"], words.STORY_HIDDEN)]
    assert not [m for m in town.tick(after=3) if isinstance(m, Edit)]  # once


# ---- the person

def test_leaving_takes_two_steps_and_says_what_stays(town):
    town.dm(ME, "/privacy")
    assert "leave" in town.buttons(town.sent[-1])
    town.tap(ME, "leave", chat=ME)
    ask = town.sent[-1]
    assert "leaveyes" in town.buttons(ask) and "۷ روز" in ask.text and "۱۴ روز" in ask.text
    assert town.player(ME)["nickname"] == NICK  # nothing happened yet
    town.tap(ME, "leaveyes", chat=ME, message_id=77)
    assert town.sent[-1] == Edit(ME, 77, words.GOODBYE)  # so its buttons are gone


def test_a_double_tap_and_later_messages_hear_that_it_is_done(town):
    go(town)
    assert town.tap(ME, "leaveyes", chat=ME, message_id=77) == words.gone(leave.WAIT)
    town.dm(ME, "/start")
    assert town.sent[-1].text == words.gone(leave.WAIT)
    town.group(ME, "/here")
    assert town.sent[-1].text == words.gone(leave.WAIT)
    assert town.store.one("SELECT COUNT(*) FROM skills WHERE player_id=1")[0] == 0  # nothing grows again
    assert "/start" not in "".join(e["text"] for e in town.app.journal.read(town.now, town.now + 1)
                                   if e["kind"] == "player" and "رفته" in e["actor"])


def test_after_a_week_the_same_person_is_a_newcomer(town):
    go(town)
    old = pid(town, ME)
    town.tick(after=leave.WAIT - 10)
    town.dm(ME, "/start")
    assert pid(town, ME) == old
    town.tick(after=20)
    town.dm(ME, "/start")
    assert pid(town, ME) != old and not town.player(ME)["banned"]


def test_deleting_does_not_open_the_door_for_somebody_who_was_banned(town):
    town.store.run("UPDATE players SET banned=1 WHERE tg_id=?", ME)
    town.dm(ME, "/start")
    assert town.sent[-1].text == words.REFUSED["banned"]
    town.dm(ME, "/privacy")
    assert "leave" in town.buttons(town.sent[-1])  # the right to leave stays
    town.dm(ME, "/forget")
    assert "۷ روز" not in town.sent[-1].text
    town.tap(ME, "leaveyes", chat=ME, message_id=77)
    town.tick(after=3)
    town.tick(after=leave.WAIT * 3)
    town.dm(ME, "/start")
    assert town.sent[-1].text == words.REFUSED["banned"] and NICK not in everything(town)


def test_the_buttons_work_only_in_private(town):
    assert town.tap(ME, "leaveyes", chat=GROUP) == words.BAD_BUTTON
    assert town.player(ME)["nickname"] == NICK


# ---- what others depend on

def refused(town):
    with pytest.raises(Refused) as refusal:
        leave.go(town.store, pid(town, ME), town.now, "x #1", "y")
    return refusal.value.code


def test_who_is_in_a_heist_leaves_after_it(town):
    event = heist.open_heist(town.store, 2, town.now)
    town.store.update_event_data(event, target="بانک")
    heist.join(town.store, event, pid(town, ME), "driver", town.now)
    assert refused(town) == "leave_tied"
    assert go(town) == words.REFUSED["leave_tied"] and town.player(ME)["nickname"] == NICK
    town.store.set_event(event, "done")
    assert go(town) == ""


@pytest.mark.parametrize("first, second", [(ME, FRIEND), (FRIEND, ME)])
def test_nobody_leaves_in_the_middle_of_a_fight(town, first, second):
    fight = fights.begin(town.store, pid(town, first), pid(town, second), "prank", ("a", "b"), 3, town.now)
    assert refused(town) == "leave_tied"
    town.store.run("UPDATE fights SET state='chase', ends_at=? WHERE id=?", town.now + 5, fight)
    assert refused(town) == "leave_tied"
    town.now += 6
    assert go(town) == ""


def test_a_thief_waits_for_the_end_of_the_case(town):
    town.store.new_event("case", 2, "open", town.now + 60, town.now,
                         {"thief": pid(town, ME), "suspects": [1, 2, 3], "title": "x", "action": 1})
    assert refused(town) == "leave_tied"


def test_the_accused_of_a_trial_waits_for_the_verdict(town):
    event = town.store.new_event("trial", 2, "vote", town.now + 60, town.now,
                                 {"type": "lawsuit", "plaintiff": 2, "defendant": 1, "action": 1, "amount": 5})
    assert refused(town) == "leave_tied"
    town.store.run("DELETE FROM events WHERE id=?", event)
    town.store.new_event("trial", 2, "vote", town.now + 60, town.now, {"type": "betrayal", "voters": [3, 1], "traitor": 3})
    assert refused(town) == "leave_tied"


def test_a_robber_and_a_holder_wait_for_the_guard(town):
    for robber, holder in ((1, 2), (2, 1)):
        town.store.run("INSERT INTO raids(job_id, player_id, holder_id, ends_at, state, data) VALUES(9,?,?,0,'wait','{}')",
                       robber, holder)
        assert refused(town) == "leave_tied"
        town.store.run("DELETE FROM raids")


def test_who_waits_for_the_referee_hears_that(town):
    town.store.busy.add(pid(town, ME))
    assert refused(town) == "busy"


def test_an_innocent_suspect_may_go_and_the_case_still_ends(town):
    event = town.store.new_event("case", 2, "open", town.now + 60, town.now, {
        "thief": pid(town, FRIEND), "suspects": [1, 2, 3], "title": "x", "action": 1, "coins": 100,
        "clues": [{"clue": "c", "yes": "y", "no": "n"}] * 3, "fits": [[True] * 3] * 3, "told": True})
    town.store.run("INSERT INTO votes VALUES(?, 3, 0)", event)
    assert go(town) == ""
    town.tick(after=61)
    assert town.store.event(event)["state"] == "done"


# ---- the dares

def test_the_card_loses_the_name_and_an_open_one_ends(town):
    store, now = town.store, town.now
    hands = [dares.offer(store, ME, "Nastaran", "group", None, now) for _ in range(2)]
    done, still = (dares.played(store, f"inline-{i}", hand.token, 0, now) for i, hand in enumerate(hands))
    dares.place(store, done, FRIEND, "Ali", "door", now)
    dares.close(store, done, now + 60)
    town.tick(after=61)
    go(town)
    town.sent.clear()
    cards = [m for m in town.tick(after=30) if isinstance(m, Card)]
    assert {card.inline_id for card in cards} == {"inline-0", "inline-1"}
    assert all("Nastaran" not in card.text for card in cards) and any("Ali" in card.text for card in cards)
    assert dares.card(store, still).state == "peace"


def test_nobody_can_send_a_revenge_to_somebody_who_left(town):
    store, now = town.store, town.now
    hand = dares.offer(store, ME, "Nastaran", "private", None, now)
    card = dares.played(store, "inline-1", hand.token, 0, now)
    dares.place(store, card, FRIEND, "Ali", "door", now)
    assert dares.offer(store, FRIEND, "Ali", "private", card, now).targeted
    go(town)
    assert not dares.offer(store, FRIEND, "Ali", "private", card, now).targeted


# ---- when something breaks

def test_a_restart_in_the_middle_finishes_the_rest(town, tmp_path):
    town.job(ME)
    town.tap(ME, f"share:{town.store.one('SELECT id FROM actions')['id']}", chat=ME)
    leave.go(town.store, pid(town, ME), town.now, "رفته #۱", "یکی")  # and then the bot stops
    again = Town(store=town.store, start=town.now + 60, journal=Journal(tmp_path / "logs", clock=lambda: again.now))
    assert [m.text for m in again.tick() if isinstance(m, Edit)] == [words.STORY_HIDDEN]
    left = "".join(file.read_text(encoding="utf-8") for file in (tmp_path / "logs").iterdir())
    assert NICK not in left


def test_a_journal_that_cannot_be_changed_is_tried_again_later(town, monkeypatch, caplog):
    tries = []

    def broken(player_id, someone):
        tries.append(player_id)
        raise OSError("read-only")

    monkeypatch.setattr(town.app.journal, "forget", broken)
    go(town)
    for _ in range(3):
        town.tick(after=3)
    assert len(tries) == 1 and "failed" in caplog.text
    town.tick(after=3600)
    assert len(tries) == 2 and leave.unfinished(town.store) == [1]


def test_nothing_is_half_deleted_when_the_database_fails(town, monkeypatch):
    a_full_life(town)
    before = everything(town)

    def broken(*args):
        raise RuntimeError("disk")

    monkeypatch.setattr(dares, "leave", broken)
    with pytest.raises(RuntimeError):
        leave.go(town.store, pid(town, ME), town.now, "رفته #۱", "یکی")
    assert everything(town) == before
