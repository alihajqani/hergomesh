"""The colour that each player gives the city."""

THEMES = ("kashi", "anar", "shab", "zaferan", "banafsh")


def theme(store, player_id) -> str:
    row = store.one("SELECT theme FROM looks WHERE player_id=?", player_id)
    return row["theme"] if row and row["theme"] in THEMES else THEMES[0]


def choose(store, player_id, name):
    if name not in THEMES:
        raise ValueError("unknown theme")
    store.run("INSERT OR REPLACE INTO looks(player_id, theme) VALUES(?,?)", player_id, name)
