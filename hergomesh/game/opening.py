"""The first minute: a new player lands in the middle of a story whose first job cannot fail.

It costs nothing and rolls no dice. What is in the bag opens the first door of a real operation.
A row in `openings` says that the story was shown, and `way` how it was answered; so it waits
through a restart and pays once.
"""

from hergomesh import judge
from hergomesh.game import body, seeds, world
from hergomesh.game.errors import Refused, check_free
from hergomesh.game.freetext import PLAN_LIMIT, _clean, _count_text, busy

PAY = 100
TOOL, SCENE = seeds.OPENING  # the tool solves the first obstacle of the scene
WAYS = ("run", "mine")  # the answers that need no model
OWN = "write"
REJECTED, OTHER = "rejected", "other"  # what else a text can be


def pending(store, player_id) -> bool:
    """The story was shown and waits for an answer."""
    return store.one("SELECT 1 FROM openings WHERE player_id=? AND way=''", player_id) is not None


def fresh(store, player_id) -> bool:
    """Who still has the story to see or to answer."""
    return pending(store, player_id) or not store.one(
        "SELECT 1 FROM openings WHERE player_id=? UNION ALL SELECT 1 FROM actions WHERE player_id=?"
        " UNION ALL SELECT 1 FROM jobs WHERE player_id=? LIMIT 1", player_id, player_id, player_id)


def untouched(store, player_id) -> bool:
    """Who has no job and no action yet, whatever became of the story."""
    return not store.one("SELECT 1 FROM actions WHERE player_id=? UNION ALL SELECT 1 FROM jobs WHERE player_id=?"
                         " LIMIT 1", player_id, player_id)


def begin(store, player_id) -> bool:
    """Whether to show the story: to who has never played, until it is answered."""
    store.run("INSERT OR IGNORE INTO openings(player_id) SELECT id FROM players WHERE id=?"
              " AND id NOT IN (SELECT player_id FROM actions) AND id NOT IN (SELECT player_id FROM jobs)",
              player_id)
    return pending(store, player_id)


def finish(store, player_id, way):
    """Pay for the first job, once."""
    with store.tx():
        if not pending(store, player_id):
            raise Refused("opening_done")
        store.run("UPDATE openings SET way=? WHERE player_id=?", way, player_id)
        store.run("UPDATE players SET coins=coins+? WHERE id=?", PAY, player_id)
        body.give_tool(store, player_id, world.find_thing(store, "tool", TOOL)["id"])


def next_scene(store, player_id) -> int | None:
    """The operation that the story leads to, until the player has taken any job."""
    row = store.one(
        "SELECT id FROM scenes WHERE key=? AND player_id IS NULL AND hidden=0"
        " AND EXISTS (SELECT 1 FROM openings WHERE player_id=? AND way!='')"
        " AND NOT EXISTS (SELECT 1 FROM jobs WHERE player_id=?)", world.key(SCENE), player_id, player_id)
    return row["id"] if row else None


async def tell(store, referee, player_id, scene, text, clock) -> tuple:
    """The player's own answer, told by the model: the way and the story. A text that is not
    allowed, or another goal, leaves the story open. Without a model the story is empty, and paid."""
    check_free(store.player(player_id), clock())
    text = _clean(text, PLAN_LIMIT)
    with busy(store, player_id):
        answer = await referee.ask(judge.OPENING_PROMPT, {
            "player": store.player(player_id)["nickname"], "scene": scene, "answer": text},
            judge.parse_opening, task="دقیقه‌ی اول")
        data = answer[0] if answer else {"allowed": True, "story": ""}
        if not data["allowed"] or data["story"] is None:
            _count_text(store, player_id, clock())
            return OTHER if data["allowed"] else REJECTED, ""
        finish(store, player_id, OWN)
        return OWN, data["story"]
