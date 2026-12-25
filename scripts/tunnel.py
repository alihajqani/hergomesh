"""Open a temporary public address for the page, and give it to the bot. For playing at home.

    .venv/bin/python scripts/tunnel.py

cloudflared gets another address each time it starts. This puts the new one in WEB_URL and restarts
the service of the bot, so that the button in Telegram leads to it. A server has an address of its own
and does not need this.
"""

import functools
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hergomesh.config import load_config  # noqa: E402

_ADDRESS = re.compile(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com")
OPEN = "Registered tunnel connection"


def address(line) -> str | None:
    found = _ADDRESS.search(line)
    return found[0] if found else None


def set_url(env, url) -> bool:
    """Put the address in the settings file; False when it is there already."""
    old = env.read_text(encoding="utf-8")
    new = re.sub(r"(?m)^WEB_URL=.*$", f"WEB_URL={url}", old, count=1)
    if new == old and f"WEB_URL={url}" not in old.splitlines():
        new = f"{old.rstrip(chr(10))}\nWEB_URL={url}\n"
    if new == old:
        return False
    part = env.with_name(env.name + ".part")  # a stop in the middle must not cost the keys
    part.touch(mode=0o600)
    part.write_text(new, encoding="utf-8")
    part.chmod(env.stat().st_mode)
    part.replace(env)
    return True


def follow(lines, env, tell, echo=functools.partial(print, flush=True)):
    """Read what cloudflared says. The address counts once the tunnel is open."""
    url = None
    for line in lines:
        echo(line)
        url = address(line) or url
        if url and OPEN in line and set_url(env, url):
            tell()


def main():
    config = load_config(ROOT / ".env")
    tunnel = subprocess.Popen(
        ["cloudflared", "tunnel", "--no-autoupdate", "--url", f"http://{config.web_host}:{config.web_port}"],
        stderr=subprocess.STDOUT, stdout=subprocess.PIPE, text=True)
    try:
        follow((line.rstrip() for line in tunnel.stdout), ROOT / ".env",
               lambda: subprocess.run(["systemctl", "--user", "try-restart", "hergomesh"]))
    finally:
        tunnel.terminate()
    sys.exit(tunnel.wait() or 1)  # it should never end, so the system starts it again


if __name__ == "__main__":
    main()
