"""Stories: sharing them, reporting them, the night newspaper, titles and bans."""

from hergomesh.game.errors import Refused
from hergomesh.referee import NEWSPAPER_TASK

SHARE_LIMIT = 3  # stories per group per minute
REPORT_LIMIT = 3
DAY = 86400


def record(store, player_id, kind, story, delta, now, layer=1) -> int:
    """Keep a story that did not come from a plan, such as the result of a heist."""
    return store.run(
        "INSERT INTO actions(player_id, kind, success, delta, story, layer, created_at)"
        " VALUES(?,?,1,?,?,?,?)", player_id, kind, delta, story, layer, now).lastrowid


def share_story(store, action_id, player_id, now):
    """Return the group and the text of a story its owner may show there."""
    action = store.one("SELECT * FROM actions WHERE id=?", action_id)
    if not action or action["player_id"] != player_id:
        raise Refused("not_yours")
    if action["hidden"]:
        raise Refused("hidden")
    hood = store.neighborhood(store.player(player_id)["neighborhood_id"])
    if hood["chat_id"] is None:
        raise Refused("no_group")
    if store.one("SELECT 1 FROM shares WHERE action_id=?", action_id):
        raise Refused("already")
    recent = store.one("SELECT COUNT(*) FROM shares WHERE chat_id=? AND created_at>?",
                       hood["chat_id"], now - 60)[0]
    if recent >= SHARE_LIMIT:
        raise Refused("limit")
    store.run("INSERT INTO shares(action_id, chat_id, created_at) VALUES(?,?,?)",
              action_id, hood["chat_id"], now)
    return hood["chat_id"], action["story"]


def unshare(store, action_id):
    """The story did not reach the group, so its owner may try again."""
    store.run("DELETE FROM shares WHERE action_id=?", action_id)


def posted(store, action_id, chat_id, message_id):
    """Remember where a story can be read, so that hiding it can remove it there."""
    store.run("INSERT OR REPLACE INTO posts(action_id, chat_id, message_id) VALUES(?,?,?)",
              action_id, chat_id, message_id)


def posts(store, action_id):
    return store.all("SELECT chat_id, message_id FROM posts WHERE action_id=?", action_id)


def is_hidden(store, action_id) -> bool:
    return bool(store.one("SELECT hidden FROM actions WHERE id=?", action_id)["hidden"])


def retell(store, action_id, story):
    """The narrator has told a recorded story."""
    store.run("UPDATE actions SET story=?, layer=1 WHERE id=?", story, action_id)


def report(store, action_id, player_id) -> bool:
    """Count one report per player; True when this report hides the story."""
    if not store.one("SELECT 1 FROM actions WHERE id=?", action_id):
        return False
    added = store.run("INSERT OR IGNORE INTO reports(action_id, player_id) VALUES(?,?)",
                      action_id, player_id).rowcount
    count = store.one("SELECT COUNT(*) FROM reports WHERE action_id=?", action_id)[0]
    if added and count == REPORT_LIMIT:
        hide(store, action_id)
        return True
    return False


def hide(store, action_id):
    store.run("UPDATE actions SET hidden=1 WHERE id=?", action_id)


def author(store, action_id):
    """The player who wrote a story. A heist story belongs to a whole crew, so it has none."""
    action = store.one("SELECT player_id FROM actions WHERE id=? AND kind!='heist'", action_id)
    return action["player_id"] if action else None


def ban(store, player_id) -> list:
    """Ban a player and hide their stories; returns the stories that were still visible."""
    with store.tx():
        store.run("UPDATE players SET banned=1 WHERE id=?", player_id)
        stories = [row["id"] for row in store.all(
            "SELECT id FROM actions WHERE player_id=? AND kind!='heist' AND hidden=0", player_id)]
        for action_id in stories:
            hide(store, action_id)
    return stories


def title(player):
    if player["betrayals"] >= 2:
        return "traitor"
    if player["thefts"] >= 10:
        return "thief"
    return None


async def newspaper(store, referee, now):
    """The five best stories of the last day, told by the narrator. None on a quiet day."""
    rows = store.all(
        "SELECT story FROM actions WHERE hidden=0 AND created_at>? ORDER BY delta DESC, id DESC"
        " LIMIT 5", now - DAY)
    if not rows:
        return None
    stories = [row["story"] for row in rows]
    text = await referee.narrate(NEWSPAPER_TASK, {"stories": stories})
    # Without the narrator the stories are listed, cut so that all five fit in one message.
    return text or "\n".join(f"• {story[:300]}" for story in stories)
