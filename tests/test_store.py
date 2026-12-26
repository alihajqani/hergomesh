import sqlite3

import pytest

from hergomesh.store import SCHEMA, Store


def test_create_and_find_player():
    s = Store(":memory:")
    p = s.create_player(7, "علي", now=100)
    assert p["coins"] == 500 and p["energy"] == 10 and p["protected_until"] == 100 + 86400
    assert s.player_by_nick("علی")["id"] == p["id"]  # Arabic yeh matches Persian yeh
    assert s.player_by_tg(7)["id"] == p["id"]


def test_longest_nickname_prefix():
    s = Store(":memory:")
    s.create_player(1, "Reza", 0)
    long = s.create_player(2, "Reza Fox", 0)
    assert s.nick_prefix("Reza Fox gets robbed")["id"] == long["id"]
    assert s.nick_prefix("Rezaei") is None  # must end at a word boundary


def test_neighborhood_per_chat_is_stable():
    s = Store(":memory:")
    a = s.neighborhood_for_chat(-100)
    assert a["id"] != 1 and s.neighborhood_for_chat(-100)["id"] == a["id"]


def test_energy_is_refilled_and_saved():
    s = Store(":memory:")
    p = s.create_player(1, "Reza", 0)
    s.run("UPDATE players SET energy=0, energy_at=0 WHERE id=?", p["id"])
    assert s.energy(p["id"], 3600) == 2
    assert s.player(p["id"])["energy"] == 2


def test_failed_transaction_changes_nothing():
    s = Store(":memory:")
    p = s.create_player(1, "Reza", 0)
    with pytest.raises(RuntimeError):
        with s.tx():
            s.run("UPDATE players SET coins=0 WHERE id=?", p["id"])
            raise RuntimeError
    assert s.player(p["id"])["coins"] == 500


def test_usage_counts_per_day():
    s = Store(":memory:")
    assert [s.bump_usage("p", "d1"), s.bump_usage("p", "d1"), s.bump_usage("p", "d2")] == [1, 2, 1]


def test_a_half_space_does_not_make_another_nickname():
    store = Store(":memory:")
    player = store.create_player(1, "Davood", now=0)
    assert store.player_by_nick("Da\u200cvood")["id"] == player["id"]


def test_an_old_database_gets_the_new_columns_once(tmp_path):
    """`CREATE TABLE IF NOT EXISTS` does not change a table that is there."""
    path = str(tmp_path / "city.db")
    old = sqlite3.connect(path)
    old.executescript(SCHEMA)  # the tables as they were, without what was added later
    old.execute("INSERT INTO dares(inline_id, state, attacker_id, claim, real, line, crowd, names, created_at, ends_at)"
                " VALUES('m1', 'open', 1, 'door', 'roof', 0, 1, '{}', 0, 0)")
    old.commit()
    assert "stake" not in {row[1] for row in old.execute("PRAGMA table_info(dares)")}
    old.close()
    for _ in range(2):
        store = Store(path)
        row = store.one("SELECT * FROM dares")
        assert (row["inline_id"], row["stake"], row["message_id"], row["pictured"]) == ("m1", 1, None, 0)
        store.db.close()
