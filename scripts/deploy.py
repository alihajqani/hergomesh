"""Put the pushed version of the bot on the server.

    .venv/bin/python scripts/deploy.py --check      # look only, change nothing
    .venv/bin/python scripts/deploy.py              # the bot is off for some seconds
    .venv/bin/python scripts/deploy.py --packages   # when pyproject.toml has other packages
    .venv/bin/python scripts/deploy.py --now        # do not wait for a plan the referee is reading

DEPLOY_HOST in `.env` is the server, such as root@example.com. Only what is committed and pushed goes
there, after all tests have passed. The server copies the database, changes the code and starts the bot;
if that does not run and reach Telegram, the old version comes back by itself. The settings (`.env`),
the systemd unit and the Cloudflare Worker are not touched.
"""

import argparse
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hergomesh.config import read_env_file  # noqa: E402

CODE = ("hergomesh", "scripts", "tests", "deploy", "docs", "pyproject.toml", "README.md")
THERE = "/opt/hergomesh"
FOLDER = f"{THERE}/.update"  # only root may write there
PATIENCE = 420  # more than the server needs, also with a way back
LOOK = (f"echo $(cat {THERE}/VERSION 2>/dev/null || echo unknown); systemctl is-active hergomesh;"
        f" cmp -s {FOLDER}/hergomesh.service /etc/systemd/system/hergomesh.service || echo other-unit")


def git(*words) -> str:
    return subprocess.run(["git", *words], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def not_ready(git=git) -> str | None:
    """Why this folder cannot be put on the server."""
    if git("status", "--porcelain", "--untracked-files=no"):
        return "there are changes that are not committed"
    git("fetch", "-q", "origin")
    if git("rev-parse", "HEAD") != git("rev-parse", "origin/main"):
        return "this is not the version of origin/main: push or pull first"
    return None


class Server:
    """One shared connection, because a server may refuse many of them in a row."""

    def __init__(self, host, folder, run=subprocess.run, sleep=time.sleep):
        self.host, self._run, self._sleep = host, run, sleep
        self.options = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=12", "-o", "ServerAliveInterval=5",
                        "-o", "ServerAliveCountMax=3", "-o", "ControlMaster=auto",
                        "-o", f"ControlPath={folder}/ssh", "-o", "ControlPersist=60"]

    def _try(self, command, tries):
        for left in range(tries - 1, -1, -1):
            try:
                return self._run(command, check=True, capture_output=True, text=True, timeout=90).stdout
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
                lost = isinstance(error, subprocess.TimeoutExpired) or error.returncode == 255 or command[0] == "scp"
                if not lost or not left:
                    raise
                self._sleep(5)

    def ask(self, command, tries=4) -> str:
        """Only for commands that may run twice."""
        return self._try(["ssh", "-n", *self.options, self.host, command], tries)

    def put(self, *paths):
        self._try(["scp", "-q", *self.options, *map(str, paths), f"{self.host}:{FOLDER}/"], 4)


def follow(server, log, sleep=time.sleep, clock=time.monotonic) -> str:
    """Wait for the result. The server goes on by itself, so a lost connection is only a pause."""
    until = clock() + PATIENCE
    while clock() < until:
        sleep(5)
        try:
            text = server.ask(f"cat {log} 2>/dev/null || true")
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            continue
        if found := re.search(r"^RESULT (.*)$", text, re.M):
            print(text[:found.start()].strip())
            return found[1]
    return f"unknown: the server did not tell. Look at {log} there"


def explain(error, started) -> str:
    """What happened and what to do now. `started` is whether the server may have begun to change."""
    program, code = error.cmd[0], getattr(error, "returncode", None)
    if program == "git" and "fetch" in error.cmd:
        what = "GitHub cannot be reached. Check the internet or the VPN of this computer and try again."
    elif program in ("ssh", "scp") and code in (None, 255) or program == "scp":
        what = "The server cannot be reached. Check the internet or the VPN of this computer and try again."
    else:
        said = (getattr(error, "stderr", None) or "").strip().splitlines()
        what = f"`{program}` failed: {said[-1][:200] if said else f'exit code {code}'}"
    if started:
        return f"{what}\nThe update may have started, and then it goes on without this computer. See it with --check."
    return f"{what}\nNothing was changed on the server."


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for name, text in (("check", "look only"), ("now", "do not wait for the referee"),
                       ("packages", "install the packages of pyproject.toml")):
        parser.add_argument(f"--{name}", action="store_true", help=text)
    wish, progress = parser.parse_args(), {"started": False}
    try:
        result = deploy(wish, progress)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        failure = explain(error, progress["started"])
    else:
        sys.exit(result not in (None, "ok"))
    sys.exit(failure)


def deploy(wish, progress) -> str | None:
    """The result that the server tells, or None after only a look."""
    host = read_env_file(ROOT / ".env").get("DEPLOY_HOST")
    if not host or host.startswith("-"):
        sys.exit("DEPLOY_HOST is not set in .env, for example root@example.com")
    if reason := not_ready():
        sys.exit(f"Not started: {reason}.")
    version = git("rev-parse", "HEAD")
    if subprocess.run([sys.executable, "scripts/test.py"], cwd=ROOT).returncode:
        sys.exit("Not started: a test failed.")
    with tempfile.TemporaryDirectory() as folder:
        server, archive = Server(host, folder), Path(folder) / "code.tgz"
        there, state, *unit = server.ask(f"mkdir -p -m 700 {FOLDER}; {LOOK}" if not wish.check else LOOK).split()
        print(f"on the server: {there[:7]}, {state}\nto be put there: {git('log', '-1', '--format=%h %s')}")
        if wish.check:
            return None
        git("archive", "--format=tar.gz", "-o", str(archive), version, *CODE)
        server.put(archive, ROOT / "deploy" / "update.py", ROOT / "deploy" / "hergomesh.service")
        number = int(time.time())
        log = f"{FOLDER}/{number}.log"
        flags = "".join(f" --{name}" for name in ("now", "packages") if getattr(wish, name))
        progress["started"] = True
        # The name of the unit makes a second try harmless: systemd refuses it while the first one runs.
        server.ask(f"test -e {log} || systemd-run --quiet --collect --unit=hergomesh-update-{number}"
                   f" -p StandardOutput=file:{log} -p StandardError=file:{log}"
                   f" /usr/bin/python3 {FOLDER}/update.py {FOLDER}/code.tgz {version}{flags}")
        result = follow(server, log)
        if "other-unit" in server.ask(LOOK):
            print("deploy/hergomesh.service differs from the one on the server; it is not changed by this script")
    print(f"result: {result}")
    return result


if __name__ == "__main__":
    main()
