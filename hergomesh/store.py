"""SQLite storage: the schema and the few queries that many modules share."""

import json
import sqlite3
from contextlib import contextmanager

from hergomesh.game.rules import (ENERGY_MAX, HALF_SPACE, PROTECT_SECONDS, START_COINS,
                                  energy_now, fa, normalize)

CENTER_ID = 1
_NAMES = ("بازار", "کوچه‌باغ", "راه‌آهن", "پشت‌بوم", "میدون", "بندر", "قنات", "دروازه")

SCHEMA = """
CREATE TABLE IF NOT EXISTS neighborhoods(
  id INTEGER PRIMARY KEY, chat_id INTEGER UNIQUE, name TEXT NOT NULL,
  events_on INTEGER NOT NULL DEFAULT 1, event_gap INTEGER NOT NULL DEFAULT 1800,
  last_event_at REAL NOT NULL DEFAULT 0, active_at REAL NOT NULL DEFAULT 0,
  chain_links INTEGER NOT NULL DEFAULT 0, chain_at REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS seen(
  player_id INTEGER NOT NULL, day INTEGER NOT NULL, PRIMARY KEY(player_id, day));
CREATE TABLE IF NOT EXISTS daily_missions(
  player_id INTEGER NOT NULL, day INTEGER NOT NULL, mission TEXT NOT NULL,
  progress INTEGER NOT NULL DEFAULT 0, claimed INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(player_id, day, mission));
CREATE TABLE IF NOT EXISTS players(
  id INTEGER PRIMARY KEY, tg_id INTEGER NOT NULL UNIQUE, nickname TEXT NOT NULL UNIQUE,
  neighborhood_id INTEGER NOT NULL DEFAULT 1, moved_at REAL NOT NULL DEFAULT 0,
  coins INTEGER NOT NULL, energy INTEGER NOT NULL, energy_at REAL NOT NULL,
  jail_until REAL NOT NULL DEFAULT 0, hospital_until REAL NOT NULL DEFAULT 0,
  protected_until REAL NOT NULL, dm INTEGER NOT NULL DEFAULT 0,
  banned INTEGER NOT NULL DEFAULT 0, betrayals INTEGER NOT NULL DEFAULT 0,
  thefts INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS actions(
  id INTEGER PRIMARY KEY, player_id INTEGER NOT NULL, target_id INTEGER, kind TEXT NOT NULL,
  success INTEGER NOT NULL, delta INTEGER NOT NULL, story TEXT NOT NULL, layer INTEGER NOT NULL,
  hidden INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS actions_player ON actions(player_id);
CREATE INDEX IF NOT EXISTS actions_target ON actions(target_id) WHERE target_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS actions_time ON actions(created_at);
CREATE TABLE IF NOT EXISTS bounties(
  id INTEGER PRIMARY KEY, placer_id INTEGER NOT NULL, target_id INTEGER NOT NULL,
  amount INTEGER NOT NULL, claimed_by INTEGER, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS bounties_open ON bounties(target_id) WHERE claimed_by IS NULL;
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, neighborhood_id INTEGER, state TEXT NOT NULL,
  ends_at REAL NOT NULL, data TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS events_open ON events(ends_at) WHERE state!='done';
CREATE INDEX IF NOT EXISTS events_action ON events(json_extract(data, '$.action'));
CREATE INDEX IF NOT EXISTS events_time ON events(kind, created_at);
CREATE TABLE IF NOT EXISTS event_members(
  event_id INTEGER NOT NULL, player_id INTEGER NOT NULL, role TEXT,
  choice TEXT NOT NULL DEFAULT 'loyal', PRIMARY KEY(event_id, player_id));
CREATE TABLE IF NOT EXISTS votes(
  event_id INTEGER NOT NULL, voter_id INTEGER NOT NULL, choice INTEGER NOT NULL,
  PRIMARY KEY(event_id, voter_id));
CREATE TABLE IF NOT EXISTS reports(
  action_id INTEGER NOT NULL, player_id INTEGER NOT NULL, PRIMARY KEY(action_id, player_id));
CREATE TABLE IF NOT EXISTS shares(
  action_id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS posts(
  action_id INTEGER NOT NULL, chat_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
  PRIMARY KEY(chat_id, message_id));
CREATE INDEX IF NOT EXISTS posts_action ON posts(action_id);
CREATE TABLE IF NOT EXISTS open_plans(player_id INTEGER PRIMARY KEY, message_id INTEGER);
CREATE TABLE IF NOT EXISTS escapes(player_id INTEGER PRIMARY KEY, jail_until REAL NOT NULL);
CREATE TABLE IF NOT EXISTS cells(player_id INTEGER PRIMARY KEY, jail_until REAL NOT NULL);
CREATE TABLE IF NOT EXISTS things(
  id INTEGER PRIMARY KEY, type TEXT NOT NULL, name TEXT NOT NULL, key TEXT NOT NULL,
  cost INTEGER NOT NULL, strong INTEGER NOT NULL DEFAULT 0, vehicle INTEGER NOT NULL DEFAULT 0,
  UNIQUE(type, key));
CREATE TABLE IF NOT EXISTS scenes(
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, key TEXT NOT NULL, tier INTEGER NOT NULL,
  card TEXT NOT NULL, player_id INTEGER, hidden INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS scene_reports(
  scene_id INTEGER NOT NULL, player_id INTEGER NOT NULL, PRIMARY KEY(scene_id, player_id));
CREATE TABLE IF NOT EXISTS skills(
  player_id INTEGER NOT NULL, thing_id INTEGER NOT NULL, level INTEGER NOT NULL DEFAULT 0,
  progress INTEGER NOT NULL DEFAULT 0, trained_at REAL NOT NULL DEFAULT 0,
  coached_at REAL NOT NULL DEFAULT 0, PRIMARY KEY(player_id, thing_id));
CREATE TABLE IF NOT EXISTS tools(
  player_id INTEGER NOT NULL, thing_id INTEGER NOT NULL, uses INTEGER NOT NULL,
  PRIMARY KEY(player_id, thing_id));
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY, player_id INTEGER NOT NULL, scene_id INTEGER NOT NULL,
  state TEXT NOT NULL, ends_at REAL NOT NULL, data TEXT NOT NULL, won INTEGER NOT NULL DEFAULT 0,
  created_at REAL NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS jobs_open ON jobs(player_id) WHERE state IN ('open', 'chase');
CREATE INDEX IF NOT EXISTS jobs_chase ON jobs(ends_at) WHERE state='chase';
CREATE INDEX IF NOT EXISTS jobs_player ON jobs(player_id);
CREATE TABLE IF NOT EXISTS chats(
  player_id INTEGER PRIMARY KEY, day INTEGER NOT NULL, count INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS waiting(player_id INTEGER PRIMARY KEY, message_id INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS openings(player_id INTEGER PRIMARY KEY, way TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS places(
  scene_id INTEGER NOT NULL, neighborhood_id INTEGER NOT NULL, card TEXT NOT NULL,
  won_at REAL NOT NULL, change TEXT NOT NULL, PRIMARY KEY(scene_id, neighborhood_id));
CREATE TABLE IF NOT EXISTS weaknesses(player_id INTEGER PRIMARY KEY, used INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS offices(
  scene_id INTEGER NOT NULL, neighborhood_id INTEGER NOT NULL, player_id INTEGER NOT NULL UNIQUE,
  since REAL NOT NULL, until REAL NOT NULL, paid INTEGER NOT NULL DEFAULT 0,
  stopped_at REAL NOT NULL DEFAULT 0, PRIMARY KEY(scene_id, neighborhood_id));
CREATE TABLE IF NOT EXISTS raids(
  job_id INTEGER PRIMARY KEY, player_id INTEGER NOT NULL, holder_id INTEGER NOT NULL,
  ends_at REAL NOT NULL, state TEXT NOT NULL, guard INTEGER NOT NULL DEFAULT 0, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fights(
  id INTEGER PRIMARY KEY, attacker_id INTEGER NOT NULL, target_id INTEGER NOT NULL, kind TEXT NOT NULL,
  state TEXT NOT NULL, way TEXT NOT NULL DEFAULT 'guard', ends_at REAL NOT NULL, action_id INTEGER,
  data TEXT NOT NULL, created_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS fights_state ON fights(state);
CREATE INDEX IF NOT EXISTS fights_action ON fights(action_id);
CREATE TABLE IF NOT EXISTS guards(
  player_id INTEGER PRIMARY KEY, tools TEXT NOT NULL DEFAULT '[]', quiet INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS studied(
  player_id INTEGER NOT NULL, target_id INTEGER NOT NULL, used INTEGER NOT NULL,
  PRIMARY KEY(player_id, target_id));
CREATE TABLE IF NOT EXISTS daily(
  player_id INTEGER NOT NULL, day INTEGER NOT NULL, tries TEXT NOT NULL, draft TEXT NOT NULL,
  solved INTEGER NOT NULL DEFAULT 0, coins INTEGER NOT NULL DEFAULT 0, idle INTEGER NOT NULL DEFAULT 0,
  shared INTEGER NOT NULL DEFAULT 0, done_at REAL, PRIMARY KEY(player_id, day));
CREATE INDEX IF NOT EXISTS daily_day ON daily(day);
CREATE TABLE IF NOT EXISTS papers(
  day INTEGER PRIMARY KEY, number INTEGER NOT NULL, data TEXT NOT NULL, made_at REAL NOT NULL,
  done INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS paper_posts(day INTEGER NOT NULL, chat_id INTEGER NOT NULL, PRIMARY KEY(day, chat_id));
CREATE TABLE IF NOT EXISTS no_paper(player_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS officers(
  player_id INTEGER PRIMARY KEY, officer INTEGER NOT NULL, met INTEGER NOT NULL, heat INTEGER NOT NULL,
  at REAL NOT NULL, last TEXT, word TEXT);
CREATE TABLE IF NOT EXISTS dare_people(
  id INTEGER PRIMARY KEY, tg_id INTEGER NOT NULL UNIQUE, week INTEGER NOT NULL DEFAULT 0,
  honor INTEGER NOT NULL DEFAULT 0, nudged INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS dare_hands(
  token TEXT PRIMARY KEY, person_id INTEGER NOT NULL, name TEXT, ways TEXT NOT NULL, line INTEGER NOT NULL,
  crowd INTEGER NOT NULL, parent_id INTEGER, target_id INTEGER, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS dares(
  id INTEGER PRIMARY KEY, inline_id TEXT NOT NULL UNIQUE, state TEXT NOT NULL, attacker_id INTEGER NOT NULL,
  target_id INTEGER, defender_id INTEGER, claim TEXT NOT NULL, real TEXT NOT NULL, guard TEXT,
  line INTEGER NOT NULL, crowd INTEGER NOT NULL, chat TEXT, parent_id INTEGER, flag_id INTEGER, names TEXT NOT NULL,
  moved INTEGER NOT NULL DEFAULT 0, after TEXT, created_at REAL NOT NULL, ends_at REAL NOT NULL, done_at REAL,
  version INTEGER NOT NULL DEFAULT 0, shown INTEGER NOT NULL DEFAULT 0, show_at REAL NOT NULL DEFAULT 0,
  tries INTEGER NOT NULL DEFAULT 0, nudged INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS dares_waiting ON dares(show_at) WHERE shown<version;
CREATE INDEX IF NOT EXISTS dares_open ON dares(ends_at) WHERE state IN ('open', 'guarded');
CREATE INDEX IF NOT EXISTS dares_still_open ON dares(ends_at) WHERE done_at IS NULL;
CREATE INDEX IF NOT EXISTS dares_done ON dares(done_at);
CREATE INDEX IF NOT EXISTS dares_parent ON dares(parent_id) WHERE parent_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS dares_attacker ON dares(attacker_id);
CREATE TABLE IF NOT EXISTS dare_votes(
  dare_id INTEGER NOT NULL, person_id INTEGER NOT NULL, honest INTEGER NOT NULL, PRIMARY KEY(dare_id, person_id));
CREATE TABLE IF NOT EXISTS dare_pairs(
  a_id INTEGER NOT NULL, b_id INTEGER NOT NULL, a_points INTEGER NOT NULL DEFAULT 0,
  b_points INTEGER NOT NULL DEFAULT 0, a_flag INTEGER NOT NULL DEFAULT 0, b_flag INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(a_id, b_id));
CREATE TABLE IF NOT EXISTS square_calls(player_id INTEGER PRIMARY KEY, told INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS crew_jobs(
  id INTEGER PRIMARY KEY, player_id INTEGER NOT NULL, kind TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS crew_jobs_player ON crew_jobs(player_id, at);
CREATE INDEX IF NOT EXISTS crew_jobs_at ON crew_jobs(at);
CREATE TABLE IF NOT EXISTS gone(
  player_id INTEGER PRIMARY KEY, until REAL, erased INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS looks(player_id INTEGER PRIMARY KEY, theme TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

# Columns that came after their table, for old and new databases alike: (table, column, declaration). Only add
# to this list, and give a default: the version before must be able to go on with the changed database.
ADDED = (
    ("dares", "stake", "INTEGER NOT NULL DEFAULT 1"),
    ("dares", "message_id", "INTEGER"),  # of a card in the square; the others are known by `inline_id`
    ("dares", "pictured", "INTEGER NOT NULL DEFAULT 0"),
)


class Store:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA secure_delete=ON")  # what a player deletes is not in the file any more
        self.db.executescript(SCHEMA)
        self._add_columns()
        self._depth = 0
        self.busy = set()  # players whose plan the referee is judging now
        self.run("INSERT OR IGNORE INTO neighborhoods(id, chat_id, name) VALUES(?, NULL, ?)",
                 CENTER_ID, "مرکز شهر")

    def _add_columns(self):
        for table, column, declaration in ADDED:
            if column not in {row["name"] for row in self.db.execute(f"PRAGMA table_info({table})")}:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")
        self.db.commit()

    def one(self, sql, *args):
        return self.db.execute(sql, args).fetchone()

    def all(self, sql, *args):
        return self.db.execute(sql, args).fetchall()

    def run(self, sql, *args):
        cursor = self.db.execute(sql, args)
        if not self._depth:
            self.db.commit()
        return cursor

    @contextmanager
    def tx(self):
        """All changes inside are saved together, or none of them."""
        self._depth += 1
        try:
            yield
        except BaseException:
            self.db.rollback()
            raise
        else:
            if self._depth == 1:
                self.db.commit()
        finally:
            self._depth -= 1

    # players

    def create_player(self, tg_id, nickname, now, neighborhood_id=CENTER_ID):
        cursor = self.run(
            "INSERT INTO players(tg_id, nickname, neighborhood_id, coins, energy, energy_at,"
            " protected_until, created_at) VALUES(?,?,?,?,?,?,?,?)",
            tg_id, normalize(nickname), neighborhood_id, START_COINS, ENERGY_MAX, now,
            now + PROTECT_SECONDS, now)
        return self.player(cursor.lastrowid)

    def player(self, player_id):
        return self.one("SELECT * FROM players WHERE id=?", player_id)

    def player_by_tg(self, tg_id):
        return self.one("SELECT * FROM players WHERE tg_id=?", tg_id)

    def player_by_nick(self, nick):
        """A half-space is often invisible, so names that differ only there are the same."""
        return self.one("SELECT * FROM players WHERE replace(nickname, ?, '')=?",
                        HALF_SPACE, normalize(nick).replace(HALF_SPACE, ""))

    def nick_prefix(self, text):
        """The player whose nickname starts this text; the longest nickname wins."""
        text = normalize(text)
        rows = self.all("SELECT * FROM players WHERE substr(?, 1, length(nickname)) = nickname"
                        " ORDER BY length(nickname) DESC", text)
        for row in rows:
            following = text[len(row["nickname"]):][:1]
            if not (following.isalnum() or following == "‌"):
                return row
        return None

    def energy(self, player_id, now) -> int:
        player = self.player(player_id)
        energy, energy_at = energy_now(player["energy"], player["energy_at"], now)
        self.run("UPDATE players SET energy=?, energy_at=? WHERE id=?",
                 energy, energy_at, player_id)
        return energy

    # neighborhoods

    def neighborhood(self, neighborhood_id):
        return self.one("SELECT * FROM neighborhoods WHERE id=?", neighborhood_id)

    def neighborhood_for_chat(self, chat_id):
        row = self.one("SELECT * FROM neighborhoods WHERE chat_id=?", chat_id)
        if row:
            return row
        count = self.one("SELECT COUNT(*) FROM neighborhoods")[0]
        name = f"محله‌ی {_NAMES[count % len(_NAMES)]} {fa(count)}"
        cursor = self.run("INSERT INTO neighborhoods(chat_id, name) VALUES(?, ?)", chat_id, name)
        return self.neighborhood(cursor.lastrowid)

    # events: heists, trials, cases and city events

    def new_event(self, kind, neighborhood_id, state, ends_at, now, data=None) -> int:
        return self.run(
            "INSERT INTO events(kind, neighborhood_id, state, ends_at, data, created_at)"
            " VALUES(?,?,?,?,?,?)",
            kind, neighborhood_id, state, ends_at, json.dumps(data or {}), now).lastrowid

    def event(self, event_id):
        return self.one("SELECT * FROM events WHERE id=?", event_id)

    def set_event(self, event_id, state, ends_at=None):
        self.run("UPDATE events SET state=?, ends_at=COALESCE(?, ends_at) WHERE id=?",
                 state, ends_at, event_id)

    def event_data(self, event_id) -> dict:
        return json.loads(self.event(event_id)["data"])

    def update_event_data(self, event_id, **values):
        self.run("UPDATE events SET data=? WHERE id=?",
                 json.dumps(self.event_data(event_id) | values), event_id)

    def members(self, event_id):
        return self.all("SELECT * FROM event_members WHERE event_id=? ORDER BY rowid", event_id)

    # small values

    def meta_get(self, key):
        row = self.one("SELECT value FROM meta WHERE key=?", key)
        return row["value"] if row else None

    def meta_set(self, key, value):
        self.run("INSERT INTO meta(key, value) VALUES(?, ?)"
                 " ON CONFLICT(key) DO UPDATE SET value=excluded.value", key, str(value))

    def bump_usage(self, name, day) -> int:
        key = f"usage:{name}:{day}"
        count = int(self.meta_get(key) or 0) + 1
        self.meta_set(key, count)
        return count
