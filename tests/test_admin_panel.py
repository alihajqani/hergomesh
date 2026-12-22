import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from hergomesh.admin_panel import _handler, collect_metrics
from hergomesh.store import Store


def test_metrics_are_read_only_and_aggregate_live_bot_data(tmp_path):
    path = tmp_path / "hergomesh.db"
    store = Store(str(path))
    player = store.create_player(9, "Test Player", 100_000)
    store.run("INSERT INTO seen(player_id, day) VALUES(?,?)", player["id"], 1)
    store.run("INSERT INTO actions(player_id, kind, success, delta, story, layer, created_at)"
              " VALUES(?, 'theft', 1, 75, 'hidden story', 1, ?)", player["id"], 100_000)
    store.run("INSERT INTO meta(key, value) VALUES(?, ?)", "usage:llm1:1970-01-02", "4")
    store.run("INSERT INTO daily_missions(player_id, day, mission, progress, claimed)"
              " VALUES(?, 1, 'play', 1, 1)", player["id"])
    store.db.close()

    data = collect_metrics(path, now=100_000)
    assert data["database"] == {"connected": True, "ready": True}
    assert data["metrics"]["players_total"] == 1
    assert data["metrics"]["active_today"] == 1
    assert data["metrics"]["missions_claimed_today"] == 1
    assert data["metrics"]["actions_24h"] == 1
    assert data["metrics"]["win_rate_7d"] == 100
    assert data["metrics"]["model_requests_today"] == [{"provider": "llm1", "requests": 4}]
    assert data["metrics"]["activity"][0]["nickname"] == "Test Player"
    assert "hidden story" not in json.dumps(data)


def test_missing_database_returns_an_empty_not_ready_state(tmp_path):
    data = collect_metrics(tmp_path / "missing.db", now=100_000)
    assert data["database"] == {"connected": False, "ready": False}
    assert data["metrics"]["players_total"] == 0


def test_metrics_endpoint_requires_token_and_serves_read_only_data(tmp_path):
    path = tmp_path / "hergomesh.db"
    store = Store(str(path))
    store.db.close()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler("a" * 32, str(path)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        endpoint = f"http://127.0.0.1:{server.server_port}/api/metrics"
        try:
            urllib.request.urlopen(endpoint, timeout=2)
            assert False, "an unauthenticated request must not succeed"
        except urllib.error.HTTPError as error:
            assert error.code == 401

        request = urllib.request.Request(endpoint, headers={"Authorization": f"Bearer {'a' * 32}"})
        with urllib.request.urlopen(request, timeout=2) as response:
            assert response.status == 200
            payload = json.load(response)
            assert payload["database"]["ready"]
            assert payload["metrics"]["players_total"] == 0
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
