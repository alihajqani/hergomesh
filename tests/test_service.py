import importlib.util
import stat
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def script(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


service, tunnel = script("service"), script("tunnel")


# ---- the bot starts by itself

def test_the_bot_comes_back_after_every_kind_of_end():
    text = service.unit("hergomesh", Path("/srv/city"))
    assert "Restart=always" in text and "StartLimitIntervalSec=0" in text  # it never gives up
    assert "ExecStart=/srv/city/.venv/bin/python -m hergomesh\n" in text
    assert "WorkingDirectory=/srv/city\n" in text and "WantedBy=default.target" in text


def test_a_stop_leaves_time_for_the_plans_that_are_running():
    from hergomesh.bot.telegram import FINISH_PLANS, FINISH_TICKS
    text = service.unit("hergomesh", Path("/srv/city"))
    seconds = int(text.split("TimeoutStopSec=")[1].split()[0])
    assert seconds > FINISH_PLANS + FINISH_TICKS


def test_a_folder_with_a_space_or_a_percent_sign_works():
    text = service.unit("hergomesh", Path("/home/me/my 100% city"))
    assert "WorkingDirectory=/home/me/my 100%% city\n" in text
    assert 'ExecStart="/home/me/my 100%% city/.venv/bin/python" -m hergomesh\n' in text


def test_install_writes_the_units_and_starts_nothing(tmp_path):
    asked = []
    service.install(tmp_path / "units", with_tunnel=True, run=asked.append)
    assert sorted(f.name for f in (tmp_path / "units").iterdir()) == [
        "hergomesh-tunnel.service", "hergomesh.service"]
    assert ["systemctl", "--user", "enable", "hergomesh.service", "hergomesh-tunnel.service"] in asked
    assert not any("start" in part or "--now" in part for command in asked for part in command)


def test_without_the_tunnel_there_is_one_unit(tmp_path):
    service.install(tmp_path / "units", with_tunnel=False, run=lambda command: None)
    assert [f.name for f in (tmp_path / "units").iterdir()] == ["hergomesh.service"]


# ---- the temporary address

def test_the_address_is_found_in_what_cloudflared_says():
    line = "2026-12-24T20:08:26Z INF |  https://fingers-namespace-penguin-quit.trycloudflare.com      |"
    assert tunnel.address(line) == "https://fingers-namespace-penguin-quit.trycloudflare.com"
    assert tunnel.address("Requesting new quick Tunnel on trycloudflare.com...") is None
    assert tunnel.address('failed: Post "https://api.trycloudflare.com/tunnel": dial tcp: timeout') is None


def test_only_the_line_with_the_address_changes(tmp_path):
    env = tmp_path / ".env"
    env.write_text("BOT_TOKEN=42:secret\nWEB_URL=https://old.example\n# WEB_URL is above\nLLM_1_KEY=k", encoding="utf-8")
    env.chmod(0o600)
    assert tunnel.set_url(env, "https://new.example")
    assert env.read_text(encoding="utf-8") == (
        "BOT_TOKEN=42:secret\nWEB_URL=https://new.example\n# WEB_URL is above\nLLM_1_KEY=k")
    assert stat.S_IMODE(env.stat().st_mode) == 0o600 and [f.name for f in tmp_path.iterdir()] == [".env"]
    assert not tunnel.set_url(env, "https://new.example")  # nothing to tell the bot


def test_a_file_without_the_line_gets_one(tmp_path):
    env = tmp_path / ".env"
    env.write_text("BOT_TOKEN=42:secret", encoding="utf-8")
    assert tunnel.set_url(env, "https://new.example")
    assert env.read_text(encoding="utf-8") == "BOT_TOKEN=42:secret\nWEB_URL=https://new.example\n"


def test_the_bot_hears_of_a_new_address_once_the_tunnel_is_open(tmp_path):
    env = tmp_path / ".env"
    env.write_text("WEB_URL=https://old.example\n", encoding="utf-8")
    told = []
    lines = ["INF |  https://one-two.trycloudflare.com  |", "INF Starting metrics server",
             "INF Registered tunnel connection connIndex=0", "INF Registered tunnel connection connIndex=1"]
    seen = []
    tunnel.follow(lines, env, lambda: told.append(env.read_text(encoding="utf-8")), seen.append)
    assert told == ["WEB_URL=https://one-two.trycloudflare.com\n"]
    assert seen == lines  # its words stay in the log


@pytest.mark.parametrize("lines", [[], ["ERR failed to request quick Tunnel"], ["INF |  https://one-two.trycloudflare.com  |"]])
def test_a_tunnel_that_did_not_open_changes_nothing(tmp_path, lines):
    env = tmp_path / ".env"
    env.write_text("WEB_URL=https://old.example\n", encoding="utf-8")
    tunnel.follow(lines, env, lambda: pytest.fail("told"), lambda line: None)
    assert env.read_text(encoding="utf-8") == "WEB_URL=https://old.example\n"
