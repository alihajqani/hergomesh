"""Read-only, token-protected web dashboard for a running Hergomesh bot.

Run with `ADMIN_PANEL_TOKEN=... python -m hergomesh.admin_panel` from the project root.
"""

import hmac
import json
import logging
import os
import sqlite3
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from hergomesh.config import read_env_file
from hergomesh.stats import PLAYED

DAY = 86400
STATIC = Path(__file__).with_name("admin_static")
REQUIRED_TABLES = {"players", "seen", "actions", "jobs", "neighborhoods", "meta"}
EMPTY = {
    "players_total": 0, "active_today": 0, "actions_24h": 0, "jobs_24h": 0,
    "win_rate_7d": 0, "active_neighborhoods": 0, "missions_claimed_today": 0,
    "model_requests_today": [], "daily_active": [], "activity": [],
}


def _db_connection(db_path):
    path = Path(db_path).expanduser().resolve()
    if not path.is_file():
        return None
    return sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=2)


def collect_metrics(db_path="hergomesh.db", now=None):
    """Read aggregate usage and a short, content-free activity feed from SQLite."""
    now = time.time() if now is None else now
    today = int(now // DAY)
    result = {"generated_at": now, "database": {"connected": False, "ready": False},
              "metrics": dict(EMPTY)}
    try:
        connection = _db_connection(db_path)
    except (OSError, sqlite3.Error):
        return result
    if connection is None:
        return result

    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        if not REQUIRED_TABLES.issubset(tables):
            result["database"]["connected"] = True
            return result
        result["database"] = {"connected": True, "ready": True}
        metrics = result["metrics"]

        def scalar(sql, args=()):
            return connection.execute(sql, args).fetchone()[0]

        metrics["players_total"] = scalar("SELECT COUNT(*) FROM players WHERE banned=0")
        metrics["active_today"] = scalar("SELECT COUNT(DISTINCT player_id) FROM seen WHERE day=?", (today,))
        metrics["actions_24h"] = scalar("SELECT COUNT(*) FROM actions WHERE created_at>=?", (now - DAY,))
        metrics["jobs_24h"] = scalar(
            f"SELECT COUNT(*) FROM jobs WHERE created_at>=? AND {PLAYED}", (now - DAY,))
        metrics["active_neighborhoods"] = scalar(
            "SELECT COUNT(*) FROM neighborhoods WHERE chat_id IS NOT NULL AND active_at>=?",
            (now - 7 * DAY,))
        if "daily_missions" in tables:
            metrics["missions_claimed_today"] = scalar(
                "SELECT COUNT(*) FROM daily_missions WHERE day=? AND claimed=1", (today,))
        wins, decisions = connection.execute(
            "SELECT COALESCE(SUM(success),0), COUNT(*) FROM actions WHERE created_at>=?",
            (now - 7 * DAY,)).fetchone()
        metrics["win_rate_7d"] = round(100 * wins / decisions) if decisions else 0

        usage_day = time.strftime("%Y-%m-%d", time.gmtime(now))
        for row in connection.execute("SELECT key, value FROM meta WHERE key LIKE 'usage:%'"):
            parts = row["key"].split(":")
            if len(parts) == 3 and parts[2] == usage_day:
                metrics["model_requests_today"].append(
                    {"provider": parts[1], "requests": int(row["value"])})
        metrics["model_requests_today"].sort(key=lambda item: item["provider"])

        counts = {row["day"]: row["active"] for row in connection.execute(
            "SELECT day, COUNT(DISTINCT player_id) AS active FROM seen"
            " WHERE day BETWEEN ? AND ? GROUP BY day", (today - 6, today))}
        metrics["daily_active"] = [
            {"day": time.strftime("%a", time.gmtime(day * DAY)), "active": counts.get(day, 0)}
            for day in range(today - 6, today + 1)]
        metrics["activity"] = [dict(row) for row in connection.execute(
            "SELECT a.created_at AS at, a.kind, a.success, a.delta, p.nickname"
            " FROM actions a LEFT JOIN players p ON p.id=a.player_id"
            " ORDER BY a.created_at DESC LIMIT 20")]
    except (sqlite3.Error, ValueError, TypeError):
        result["database"] = {"connected": True, "ready": False}
        result["metrics"] = dict(EMPTY)
    finally:
        connection.close()
    return result


def _handler(token, db_path):
    class Handler(BaseHTTPRequestHandler):
        server_version = "HergomeshPanel/1.0"

        def log_message(self, format_, *args):
            # Do not log headers or query values; requests contain no credentials in URLs.
            logging.getLogger("hergomesh.admin").info("%s - %s", self.client_address[0], format_ % args)

        def _send(self, status, content_type, body):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'self'; script-src 'self'; "
                             "connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/api/metrics":
                supplied = self.headers.get("Authorization", "")
                expected = f"Bearer {token}"
                if not hmac.compare_digest(supplied, expected):
                    self._send(401, "application/json; charset=utf-8",
                               b'{"error":"authentication_required"}')
                    return
                payload = json.dumps(collect_metrics(db_path), ensure_ascii=False).encode("utf-8")
                self._send(200, "application/json; charset=utf-8", payload)
                return
            assets = {"/": ("index.html", "text/html; charset=utf-8"),
                      "/app.css": ("app.css", "text/css; charset=utf-8"),
                      "/app.js": ("app.js", "text/javascript; charset=utf-8")}
            asset = assets.get(path)
            if asset is None:
                self._send(404, "text/plain; charset=utf-8", b"not found")
                return
            filename, content_type = asset
            try:
                body = (STATIC / filename).read_bytes()
            except OSError:
                self._send(500, "text/plain; charset=utf-8", b"dashboard asset missing")
                return
            self._send(200, content_type, body)

        def do_POST(self):
            self._send(405, "text/plain; charset=utf-8", b"method not allowed")

    return Handler


def main():
    settings = read_env_file(".env") | dict(os.environ)
    token = settings.get("ADMIN_PANEL_TOKEN", "")
    if len(token) < 24:
        sys.exit("Set ADMIN_PANEL_TOKEN to a random secret of at least 24 characters.")
    host = settings.get("PANEL_HOST") or "127.0.0.1"
    try:
        port = int(settings.get("PANEL_PORT") or "8765")
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        sys.exit("PANEL_PORT must be an integer from 1 to 65535.")
    db_path = settings.get("DB_PATH") or "hergomesh.db"
    server = ThreadingHTTPServer((host, port), _handler(token, db_path))
    print(f"Hergomesh admin panel listening on http://{host}:{port}")
    print(f"Read-only database path: {Path(db_path).expanduser().resolve()}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nAdmin panel stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
