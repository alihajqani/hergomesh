"""The night newspaper: one edition a day for the whole city, kept so that it can be read later.

The code collects what happened; the narrator only tells the five best stories, with one request.
`paper_posts` says who was served, so a restart in the middle serves the others and nobody twice.
"""

import json
import time

from hergomesh.bot import texts
from hergomesh.game import daily, places, whodunit
from hergomesh.referee import NEWSPAPER_TASK

DAY = 86400
STORIES, CHANGES, CASES, WANTED = 5, 2, 3, 3
AWAY = 3  # days without playing, after which a player is not written to


def date(now) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(now))


def today(now) -> int:
    return int(now // DAY)


def make(store, now) -> bool:
    """Put together the edition of this day. False on a day without anything to tell."""
    since, day = now - DAY, today(now)
    stories = [row["id"] for row in store.all(  # a thief who is still a secret is not named
        "SELECT id FROM actions WHERE hidden=0 AND (created_at>? OR id IN (SELECT value FROM json_each(?)))"
        " AND id NOT IN (SELECT value FROM json_each(?)) ORDER BY delta DESC, id DESC LIMIT ?",
        since, json.dumps(whodunit.solved_since(store, since)), json.dumps(list(whodunit.masked(store))), STORIES)]
    cases = whodunit.recent(store, since, CASES)
    changes = [change for change in places.changes(store, CHANGES) if change["won_at"] > since]
    tried, solved = daily.crowd(store, day)
    before = daily.crowd(store, day - 1)[0] > 0  # somebody waits for the answer of yesterday
    if not (stories or changes or cases or tried or before):
        return False
    attacks, caught = store.one("SELECT COUNT(*), COUNT(CASE WHEN state='caught' THEN 1 END) FROM fights"
                                " WHERE action_id IS NOT NULL AND created_at>?", since)
    data = {
        "stories": stories, "told": None, "changes": changes, "cases": cases, "attacks": attacks, "caught": caught,
        "daily": {"day": day, "tried": tried, "solved": solved, "hood": daily.best_hood(store, day),
                  "before": before},
        "wanted": [tuple(row) for row in store.all(
            "SELECT p.nickname, SUM(b.amount) AS coins FROM bounties b JOIN players p ON p.id=b.target_id"
            " WHERE b.claimed_by IS NULL AND p.banned=0 GROUP BY p.id ORDER BY coins DESC, p.id LIMIT ?", WANTED)]}
    store.run("INSERT OR IGNORE INTO papers(day, number, data, made_at)"
              " SELECT ?, COUNT(*)+1, ?, ? FROM papers", day, json.dumps(data, ensure_ascii=False), now)
    return True


def _visible(store, data) -> list:
    """The stories of an edition that nobody has hidden since."""
    rows = [store.one("SELECT story FROM actions WHERE id=? AND hidden=0", action_id) for action_id in data["stories"]]
    return [row["story"] for row in rows if row]


async def narrate(store, referee, day):
    """Let the narrator tell the stories, once. Without the narrator they are listed."""
    row = store.one("SELECT data FROM papers WHERE day=?", day)
    data = json.loads(row["data"])
    stories = _visible(store, data)
    if data["told"] is not None:
        return
    data["told"] = stories and await referee.narrate(NEWSPAPER_TASK, {"stories": stories}) or ""
    store.run("UPDATE papers SET data=? WHERE day=?", json.dumps(data, ensure_ascii=False), day)


def last(store):
    """The newest edition that has been printed."""
    return store.one("SELECT * FROM papers WHERE json_extract(data, '$.told') IS NOT NULL OR done=1"
                     " ORDER BY day DESC LIMIT 1")


def unsent(store, day):
    """The edition of this day, while somebody may still be waiting for it."""
    return store.one("SELECT * FROM papers WHERE day=? AND done=0", day)


def stories(store, row) -> str:
    """The news part. When one of its stories was hidden, what the narrator made of it goes too."""
    data = json.loads(row["data"])
    seen = _visible(store, data)
    if data["told"] and len(seen) == len(data["stories"]):
        return data["told"]
    return "\n".join(f"• {story[:300]}" for story in seen)


def text(store, row) -> str:
    return texts.paper(row["number"], stories(store, row), json.loads(row["data"]))


# ---- the readers

def wanted(store, player_id) -> bool:
    """Whether this player wants the paper in private."""
    return not store.one("SELECT 1 FROM no_paper WHERE player_id=?", player_id)


def toggle(store, player_id) -> bool:
    if wanted(store, player_id):
        store.run("INSERT INTO no_paper(player_id) VALUES(?)", player_id)
        return False
    store.run("DELETE FROM no_paper WHERE player_id=?", player_id)
    return True


def readers(store, day, chats) -> list:
    """Players who get it in private: who played lately, wants it, and has no group that gets it."""
    marks = ",".join("?" * len(chats))
    return [row["tg_id"] for row in store.all(
        "SELECT p.tg_id FROM players p JOIN neighborhoods n ON n.id=p.neighborhood_id"
        " WHERE p.dm=1 AND p.banned=0 AND p.id NOT IN (SELECT player_id FROM no_paper)"
        " AND p.id IN (SELECT player_id FROM seen WHERE day>?)"
        f" AND (n.chat_id IS NULL OR n.chat_id NOT IN ({marks})) ORDER BY p.id", day - AWAY, *chats)]


def serve(store, day, chat_id) -> bool:
    """Take the turn of this chat, before the message goes out. False when it had its paper."""
    return bool(store.run("INSERT OR IGNORE INTO paper_posts(day, chat_id) VALUES(?,?)", day, chat_id).rowcount)


def finish(store, day):
    with store.tx():
        store.run("UPDATE papers SET done=1 WHERE day=?", day)
        store.run("DELETE FROM paper_posts WHERE day<=?", day)
