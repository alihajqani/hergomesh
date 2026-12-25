"""Let the system start the bot after a crash and after the computer was off.

    .venv/bin/python scripts/service.py install            # on a server
    .venv/bin/python scripts/service.py install --tunnel   # at home, where the address changes
    .venv/bin/python scripts/service.py remove

This writes units for systemd in the home folder of this user; it needs no root. It starts nothing.
A bot that already runs keeps running: `systemctl --user start hergomesh` waits until that one has
stopped, because only one copy can hold the city.
"""

import argparse
import getpass
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UNITS = Path.home() / ".config" / "systemd" / "user"
STOP_SECONDS = 60  # more than the bot takes to finish the plans that are running

WHAT = {"hergomesh": ("Hergomesh, the game in Telegram", "-m hergomesh"),
        "hergomesh-tunnel": ("A temporary public address for the page of Hergomesh", "scripts/tunnel.py")}


def unit(name, root=ROOT) -> str:
    title, arguments = WHAT[name]
    folder = str(root).replace("%", "%%")
    python = f"{folder}/.venv/bin/python"
    return f"""[Unit]
Description={title}
StartLimitIntervalSec=0

[Service]
WorkingDirectory={folder}
ExecStart={f'"{python}"' if " " in python else python} {arguments}
Restart=always
RestartSec=10
TimeoutStopSec={STOP_SECONDS}

[Install]
WantedBy=default.target
"""


def _run(command):
    print("$", *command)
    subprocess.run(command, check=True)


def install(units=UNITS, with_tunnel=False, run=_run):
    names = [name for name in WHAT if with_tunnel or name != "hergomesh-tunnel"]
    units.mkdir(parents=True, exist_ok=True)
    for name in names:
        (units / f"{name}.service").write_text(unit(name), encoding="utf-8")
    run(["systemctl", "--user", "daemon-reload"])
    run(["systemctl", "--user", "enable", *(f"{name}.service" for name in names)])
    run(["loginctl", "enable-linger", getpass.getuser()])  # also before anybody logs in


def remove(units=UNITS, run=_run):
    """Stop the services and forget them."""
    names = [f"{name}.service" for name in WHAT if (units / f"{name}.service").exists()]
    if names:
        run(["systemctl", "--user", "disable", "--now", *names])
    for name in names:
        (units / name).unlink()
    run(["systemctl", "--user", "daemon-reload"])


def main():
    parser = argparse.ArgumentParser(description="Start the bot with the system")
    parser.add_argument("action", choices=("install", "remove"))
    parser.add_argument("--tunnel", action="store_true", help="also open a temporary public address")
    wish = parser.parse_args()
    try:
        install(with_tunnel=wish.tunnel) if wish.action == "install" else remove()
    except (OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"That did not work: {error}")


if __name__ == "__main__":
    main()
