"""Numbers that tell the owner whether the city is alive."""

import statistics

from hergomesh.game import crew, daily, dares, square

DAY = 86400
# Opening a job is free, so a look at one is not an operation. A job counts from its first step.
PLAYED = "(won=1 OR json_extract(data, '$.steps')>0)"


def seen(store, player_id, now):
    """Remember that this player did something today."""
    store.run("INSERT OR IGNORE INTO seen(player_id, day) VALUES(?,?)", player_id, int(now // DAY))


def removed(store):
    store.meta_set("removed", int(store.meta_get("removed") or 0) + 1)


def invited(store):
    """Somebody new came with the card of a friend."""
    store.meta_set("invited", int(store.meta_get("invited") or 0) + 1)


def _came_back(store, days, today):
    """(percent, players) who played again this many days after their first day."""
    players, back = store.one(
        "SELECT COUNT(*), COUNT(seen.player_id) FROM"
        " (SELECT player_id, MIN(day) AS first FROM seen GROUP BY player_id) AS start"
        " LEFT JOIN seen ON seen.player_id=start.player_id AND seen.day=start.first+?"
        " WHERE start.first+?<?", days, days, today)  # only days that are over
    return (round(100 * back / players), players) if players else None


def _second_job(store, now):
    """(percent, players) who started a second operation within a week of their first."""
    players, again = store.one(
        "SELECT COUNT(*), COUNT(CASE WHEN EXISTS(SELECT 1 FROM jobs WHERE player_id=first.player_id"
        f" AND {PLAYED}"
        " AND id!=first.id AND created_at<=first.at+?) THEN 1 END) FROM"
        " (SELECT player_id, MIN(id) AS id, MIN(created_at) AS at FROM jobs"
        f" WHERE {PLAYED} GROUP BY player_id) AS first"
        " WHERE at+?<=?", 7 * DAY, 7 * DAY, now)  # only weeks that are over
    return (round(100 * again / players), players) if players else None


def _answered(store):
    """(percent, attacks) of the attacks that the other player answered in time."""
    count, live = store.one("SELECT COUNT(*), COUNT(CASE WHEN way!='guard' THEN 1 END) FROM fights"
                            " WHERE action_id IS NOT NULL")
    return (round(100 * live / count), count) if count else None


def _daily(store, today):
    """(percent, players) of those who tried the puzzle of today and solved it."""
    tried, solved = daily.crowd(store, today)
    return (round(100 * solved / tried), tried) if tried else None


def report(store, now, with_square=False) -> dict:
    today = int(now // DAY)

    def count(sql, *args):
        return store.one(sql, *args)[0]

    crews = [row[0] for row in store.all(
        "SELECT COUNT(*) FROM event_members JOIN events ON events.id=event_members.event_id"
        " WHERE events.kind='heist' GROUP BY events.id")]
    stories = count("SELECT COUNT(*) FROM actions")
    return {
        "jobs": (count(f"SELECT COUNT(*) FROM jobs WHERE {PLAYED}"), count("SELECT COUNT(*) FROM jobs WHERE won=1")),
        "again": _second_job(store, now),
        "players": count("SELECT COUNT(DISTINCT player_id) FROM seen"),
        "today": count("SELECT COUNT(*) FROM seen WHERE day=?", today),
        "week": count("SELECT COUNT(DISTINCT player_id) FROM seen WHERE day>?", today - 7),
        "next_day": _came_back(store, 1, today),
        "next_week": _came_back(store, 7, today),
        "neighborhoods": count("SELECT COUNT(*) FROM neighborhoods"
                               " WHERE chat_id IS NOT NULL AND active_at>?", now - 7 * DAY),
        "answered": _answered(store),
        "dares": dares.numbers(store) | {"rate": dares.rate(store, now)},
        "square": square.week(store, now) if with_square else None,
        "crew_jobs": crew.week(store, now),  # of the people of a dare; "crew" is the size of a heist
        "daily": _daily(store, today),
        "invited": int(store.meta_get("invited") or 0),
        "removed": int(store.meta_get("removed") or 0),
        "crew": round(statistics.median(crews)) if crews else 0,
        "layers": [tuple(row) for row in store.all(
            "SELECT layer, COUNT(*) FROM actions WHERE kind!='heist' GROUP BY layer ORDER BY layer")],
        "reports": round(100 * count("SELECT COUNT(*) FROM reports") / stories) if stories else 0,
    }
