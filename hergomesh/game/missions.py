"""Small daily goals tied to the game's existing operation loop."""

DAY = 86400  # UTC day boundary, matching the rest of the game's daily counters.

MISSIONS = (
    {"key": "play", "title": "یه نقشه رو اجرا کن", "reward": 50},
    {"key": "scout", "title": "یه بار شناسایی کن", "reward": 50},
    {"key": "train", "title": "یه مهارت رو تمرین کن", "reward": 50},
)
_BY_KEY = {mission["key"]: mission for mission in MISSIONS}


def today(now: float) -> int:
    return int(now // DAY)


def progress(store, player_id: int, key: str, now: float) -> bool:
    """Advance one of today's goals, capped at completion. Return whether it changed."""
    if key not in _BY_KEY:
        return False
    day = today(now)
    with store.tx():
        cursor = store.run(
            "INSERT INTO daily_missions(player_id, day, mission, progress, claimed)"
            " VALUES(?,?,?,1,0) ON CONFLICT(player_id, day, mission)"
            " DO UPDATE SET progress=1 WHERE daily_missions.progress<1",
            player_id, day, key)
    return cursor.rowcount == 1


def status(store, player_id: int, now: float) -> list[dict]:
    day = today(now)
    rows = {row["mission"]: row for row in store.all(
        "SELECT mission, progress, claimed FROM daily_missions WHERE player_id=? AND day=?",
        player_id, day)}
    return [mission | {"progress": rows.get(mission["key"], {"progress": 0})["progress"],
                       "claimed": bool(rows.get(mission["key"], {"claimed": 0})["claimed"])}
            for mission in MISSIONS]


def claim(store, player_id: int, key: str, now: float) -> int | None:
    """Atomically mark a completed goal and pay it once. None means unavailable/already claimed."""
    mission = _BY_KEY.get(key)
    if mission is None:
        return None
    day = today(now)
    with store.tx():
        cursor = store.run(
            "UPDATE daily_missions SET claimed=1 WHERE player_id=? AND day=? AND mission=?"
            " AND progress>=1 AND claimed=0",
            player_id, day, key)
        if cursor.rowcount != 1:
            return None
        store.run("UPDATE players SET coins=coins+? WHERE id=?", mission["reward"], player_id)
    return mission["reward"]
