"""The part of an update that runs on the computer of the owner."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("deploy", Path(__file__).resolve().parents[1] / "scripts" / "deploy.py")
deploy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(deploy)


def fake_git(**answers):
    return lambda *words: answers.get({"status": "status", "rev-parse": words[-1].replace("/", "_")}.get(words[0]), "")


@pytest.mark.parametrize("answers, reason", [
    ({"HEAD": "a", "origin_main": "a"}, None),
    ({"HEAD": "a", "origin_main": "a", "status": " M x.py"}, "not committed"),
    ({"HEAD": "b", "origin_main": "a"}, "push or pull")])
def test_only_what_is_pushed_goes_to_the_server(answers, reason):
    found = deploy.not_ready(fake_git(**answers))
    assert found is None if reason is None else reason in found


def server(*answers, pauses=None):
    answers = list(answers)

    def run(command, **_):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return subprocess.CompletedProcess(command, 0, answer)

    return deploy.Server("root@x", "/tmp", run=run, sleep=(pauses if pauses is not None else []).append)


LOST = subprocess.CalledProcessError(255, "ssh")


def test_a_lost_connection_is_tried_again_but_a_failed_command_is_not():
    pauses = []
    assert server(LOST, subprocess.TimeoutExpired("ssh", 1), "fine", pauses=pauses).ask("x") == "fine"
    assert len(pauses) == 2
    with pytest.raises(subprocess.CalledProcessError):
        server(subprocess.CalledProcessError(1, "ssh"), "fine").ask("x")


def test_the_result_is_found_also_after_the_connection_was_lost():
    at = [0]

    def sleep(seconds):
        at[0] += seconds

    link = server("", LOST, LOST, LOST, LOST, "the new version does not run\nRESULT back\n")
    assert deploy.follow(link, "log", sleep, lambda: at[0]) == "back"
    silent = server(*[""] * 200)
    assert deploy.follow(silent, "log", sleep, lambda: at[0]).startswith("unknown")


def test_everything_the_bot_needs_is_in_the_archive():
    assert {"hergomesh", "pyproject.toml", "deploy"} <= set(deploy.CODE) and ".env" not in deploy.CODE


# ---- what the owner reads when something fails

def failed(command, code, stderr=""):
    return subprocess.CalledProcessError(code, command, stderr=stderr)


@pytest.mark.parametrize("error, started, parts", [
    (failed(["git", "fetch", "-q", "origin"], 128, "kex: reset\nfatal: Could not read"), False,
     ["GitHub", "internet", "Nothing was changed"]),
    (failed(["ssh", "-n", "root@x", "cat"], 255, "Connection reset"), False, ["server", "Nothing was changed"]),
    (subprocess.TimeoutExpired(["scp", "a"], 90), False, ["server", "Nothing was changed"]),
    (failed(["ssh", "-n", "root@x", "cat"], 255), True, ["server", "--check", "goes on"]),
    (failed(["ssh", "-n", "root@x", "mkdir"], 1, "mkdir: no space"), False, ["mkdir: no space", "Nothing was changed"])])
def test_a_failure_is_told_in_a_sentence(error, started, parts):
    text = deploy.explain(error, started)
    assert all(part in text for part in parts) and len(text) < 400
    assert started == ("Nothing was changed" not in text)


def test_the_script_ends_with_that_sentence_and_no_traceback(monkeypatch):
    def offline(wish, progress):
        raise failed(["git", "fetch"], 128)

    monkeypatch.setattr(deploy, "deploy", offline)
    monkeypatch.setattr(deploy.sys, "argv", ["deploy.py", "--check"])
    with pytest.raises(SystemExit, match="GitHub") as ended:
        deploy.main()
    assert ended.value.__suppress_context__ or ended.value.__context__ is None


@pytest.mark.parametrize("written, version", (("abc123", "abc123"), ("abc123\n", "abc123"), (None, "unknown")))
def test_the_version_on_the_server_is_a_word_of_its_own(tmp_path, monkeypatch, written, version):
    """The server writes VERSION without a new line, and the state of the bot stuck to it."""
    if written is not None:
        (tmp_path / "VERSION").write_text(written)
    look = deploy.LOOK.replace(deploy.THERE, str(tmp_path)).replace("systemctl is-active hergomesh", "echo active")
    said = subprocess.run(["sh", "-c", look], capture_output=True, text=True).stdout.split()
    assert said[:2] == [version, "active"]
