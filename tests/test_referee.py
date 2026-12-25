import asyncio
import json
import threading
import time
from email.message import Message
from http.client import RemoteDisconnected
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError

import pytest

from hergomesh.referee import (ContentRefused, Provider, Referee, endpoint, http_transport,
                               read_json)

GOOD = json.dumps({"allowed": True, "kind": "theft", "difficulty": 2,
                   "success_text": "Cat robbed the bank.", "fail_text": "Cat got caught."})
ONE = Provider("one", "https://one.example/v1", "k1", "m1", disable_thinking=True)
TWO = Provider("two", "https://two.example", "k2", "m2")


class Fake:
    """Answers per provider key: a string is returned, an exception is raised."""

    def __init__(self, **answers):
        self.answers = answers
        self.calls = []

    def __call__(self, url, api_key, body, timeout):
        self.calls.append((url, api_key, body))
        answer = self.answers[api_key]
        if isinstance(answer, list):
            answer = answer.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def judge(referee, plan="I rob the bank", target=None):
    return asyncio.run(referee.judge(plan, "Cat", target))


def test_endpoint_accepts_root_v1_or_full_path():
    full = "https://a.example/v1/chat/completions"
    assert endpoint("https://a.example") == endpoint("https://a.example/v1/") == full
    assert endpoint(full) == full


def test_first_provider_answers():
    fake = Fake(k1=GOOD)
    verdict = judge(Referee([ONE, TWO], transport=fake))
    assert (verdict.layer, verdict.difficulty, verdict.kind, verdict.allowed) == (1, 2, "theft", True)
    url, _, body = fake.calls[0]
    assert url == "https://one.example/v1/chat/completions"
    assert body["thinking"] == {"type": "disabled"} and body["model"] == "m1"


def test_bad_output_falls_to_second():
    fake = Fake(k1="hello", k2="```json\n" + GOOD + "\n```")
    assert judge(Referee([ONE, TWO], transport=fake)).layer == 2


@pytest.mark.parametrize("bad", [{"difficulty": 9}, {"difficulty": True}, {"success_text": ""},
                                 {"allowed": "yes"}])
def test_value_out_of_range_is_a_failure(bad):
    fake = Fake(k1=json.dumps(json.loads(GOOD) | bad), k2=GOOD)
    assert judge(Referee([ONE, TWO], transport=fake)).layer == 2


def test_unknown_kind_becomes_other_and_refusal_needs_no_text():
    fake = Fake(k1=[json.dumps(json.loads(GOOD) | {"kind": "magic"}), '{"allowed": false}'])
    referee = Referee([ONE], transport=fake)
    assert judge(referee).kind == "other"
    assert judge(referee).allowed is False


def test_model_text_loses_links():
    answer = json.loads(GOOD) | {"success_text": "go to t.me/abc and @someone"}
    verdict = judge(Referee([ONE], transport=Fake(k1=json.dumps(answer))))
    assert "t.me" not in verdict.success_text and "@" not in verdict.success_text


def test_all_fail_gives_template():
    fake = Fake(k1=TimeoutError(), k2=OSError("429"))
    verdict = judge(Referee([ONE, TWO], transport=fake), plan="my-secret-word")
    assert (verdict.layer, verdict.difficulty, verdict.allowed) == (3, 3, True)
    assert "Cat" in verdict.success_text and "secret" not in verdict.success_text + verdict.fail_text


def test_circuit_opens_after_three_failures():
    now = [0.0]
    fake = Fake(k1=[OSError()] * 3 + [GOOD], k2=GOOD)
    referee = Referee([ONE, TWO], transport=fake, clock=lambda: now[0])
    for _ in range(4):
        judge(referee)
    assert [key for _, key, _ in fake.calls].count("k1") == 3
    now[0] = 301
    assert judge(referee).layer == 1


def test_daily_limit_skips_provider():
    paid = Provider("paid", "https://p.example", "k1", "m", daily_limit=1)
    referee = Referee([paid], transport=Fake(k1=GOOD))
    assert [judge(referee).layer, judge(referee).layer] == [1, 3]


def test_long_queue_goes_to_the_next_provider():
    async def two_at_once(referee):
        return await asyncio.gather(referee.judge("plan a", "Cat"), referee.judge("plan b", "Cat"))

    fake = Fake(k1=GOOD, k2=GOOD)

    def slow(*args):
        time.sleep(0.05)  # a real request takes time, so the two overlap
        return fake(*args)

    referee = Referee([ONE, TWO], transport=slow, concurrency=1, max_wait=1)
    assert [v.layer for v in asyncio.run(two_at_once(referee))] == [1, 2]


def test_narrate_returns_text_or_none():
    assert asyncio.run(Referee([], transport=Fake()).narrate("news", {})) is None
    referee = Referee([ONE], transport=Fake(k1="line one\n\nline two t.me/x"))
    assert asyncio.run(referee.narrate("news", {})) == "line one\nline two"


def test_request_holds_only_plan_and_nicknames():
    fake = Fake(k1=GOOD)
    judge(Referee([ONE], transport=fake), plan="a plan", target="Fox")
    user = json.loads(fake.calls[0][2]["messages"][1]["content"])
    assert user == {"player": "Cat", "target": "Fox", "plan": "a plan"}


def test_transport_reads_content_and_never_follows_redirects():
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(self.path)
            self.rfile.read(int(self.headers["Content-Length"]))
            if self.path == "/moved":
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.end_headers()
                return
            body = json.dumps({"choices": [{"message": {"content": "fine"}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            seen.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        assert http_transport(base + "/ok", "secret", {}, 5) == "fine"
        with pytest.raises(OSError):
            http_transport(base + "/moved", "secret", {}, 5)
    finally:
        server.shutdown()
        server.server_close()
    assert seen == ["/ok", "/moved"]


def test_requests_already_waiting_leave_a_provider_that_went_down():
    fake = Fake(k1=OSError(), k2=GOOD)

    def slow(*args):
        time.sleep(0.01)
        return fake(*args)

    async def crowd(referee):
        return await asyncio.gather(*(referee.judge("a plan", "Cat") for _ in range(8)))

    referee = Referee([ONE, TWO], transport=slow, concurrency=1, max_wait=10_000)
    assert [v.layer for v in asyncio.run(crowd(referee))] == [2] * 8
    assert [key for _, key, _ in fake.calls].count("k1") == 3


def status(code):
    return HTTPError("https://one.example", code, "x", Message(), None)


def test_a_request_the_provider_rejects_does_not_close_it_for_everyone():
    for bad in (status(400), status(422), "Sorry, I cannot."):
        fake = Fake(k1=[bad] * 3 + [GOOD], k2=GOOD)
        referee = Referee([ONE, TWO], transport=fake)
        assert [judge(referee).layer for _ in range(4)] == [2, 2, 2, 1]


def test_a_provider_that_is_overloaded_or_refuses_the_key_is_left_alone():
    for code in (401, 402, 500):
        fake = Fake(k1=[status(code)] * 3 + [GOOD], k2=GOOD)
        referee = Referee([ONE, TWO], transport=fake)
        assert [judge(referee).layer for _ in range(4)] == [2, 2, 2, 2]


def test_refused_content_is_a_refused_plan_and_not_a_failure():
    fake = Fake(k1=[ContentRefused()] * 3 + [GOOD], k2=GOOD)
    referee = Referee([ONE, TWO], transport=fake)
    assert [judge(referee).allowed for _ in range(4)] == [False, False, False, True]
    assert all(key == "k1" for _, key, _ in fake.calls)
    assert asyncio.run(Referee([ONE], transport=Fake(k1=ContentRefused())).narrate("news", {})) is None


def answering(code, payload):
    """The URL of a server that gives this answer, and the server to close."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}/", server


@pytest.mark.parametrize("code, payload, error", [
    (400, {"error": {"message": "Content Exists Risk"}}, ContentRefused),
    (403, {"error": {"code": "content_filter"}}, ContentRefused),
    (200, {"choices": [{"finish_reason": "content_filter", "message": {"content": ""}}]},
     ContentRefused),
    (400, {"error": {"message": "unknown field: thinking"}}, HTTPError),
])
def test_transport_tells_refused_content_from_a_bad_request(code, payload, error):
    url, server = answering(code, payload)
    try:
        with pytest.raises(error):
            http_transport(url, "secret", {}, 5)
    finally:
        server.shutdown()
        server.server_close()


def test_a_dropped_connection_is_tried_once_more():
    fake = Fake(k1=[RemoteDisconnected(), "a story"])
    referee = Referee([ONE], transport=fake, retry_after=0)
    assert asyncio.run(referee.narrate("news", {})) == "a story"


def test_a_connection_that_stays_down_goes_to_the_next_provider():
    fake = Fake(k1=URLError(ConnectionRefusedError()), k2=GOOD)
    assert judge(Referee([ONE, TWO], transport=fake, retry_after=0)).layer == 2
    assert [key for _, key, _ in fake.calls] == ["k1", "k1", "k2"]


@pytest.mark.parametrize("error", [TimeoutError(), URLError(TimeoutError()),
                                   HTTPError("", 500, "", Message(), None)])
def test_a_slow_or_broken_provider_is_not_asked_twice(error):
    fake = Fake(k1=error, k2=GOOD)
    judge(Referee([ONE, TWO], transport=fake, retry_after=0))
    assert [key for _, key, _ in fake.calls] == ["k1", "k2"]


def test_a_second_try_counts_towards_the_daily_limit():
    paid = Provider("paid", "https://p.example", "k1", "m", daily_limit=1)
    fake = Fake(k1=[RemoteDisconnected(), GOOD])
    assert judge(Referee([paid], transport=fake, retry_after=0)).layer == 3
    assert len(fake.calls) == 1


def test_ask_returns_the_parsed_answer_and_its_layer():
    sent = []

    def transport(url, key, body, timeout):
        sent.append(body)
        if len(sent) == 1:
            return "not json"
        return '{"allowed": true, "n": 7}'

    providers = [Provider("a", "http://a", "k", "m"), Provider("b", "http://b", "k", "m")]
    referee = Referee(providers, transport=transport)
    answer = asyncio.run(referee.ask("the prompt", {"x": "متن"}, read_json, max_tokens=1500))
    assert answer == ({"allowed": True, "n": 7}, 2)
    assert sent[1]["max_tokens"] == 1500 and "متن" in sent[1]["messages"][1]["content"]


def test_ask_without_a_model_is_none():
    assert asyncio.run(Referee([]).ask("p", {}, read_json)) is None


def too_many(retry_after=None):
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return HTTPError("http://x", 429, "Too many requests", headers, None)


def test_a_crowded_provider_honors_a_short_retry_after_header(monkeypatch):
    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr("hergomesh.referee.asyncio.sleep", sleep)
    fake = Fake(k1=[too_many(2), GOOD])
    answer = asyncio.run(Referee([ONE], transport=fake, crowded_after=(5,)).ask(
        "prompt", {}, read_json))
    assert answer == ({"allowed": True, "kind": "theft", "difficulty": 2,
                       "success_text": "Cat robbed the bank.", "fail_text": "Cat got caught."}, 1)
    assert waits == [2.0]


def test_a_long_retry_after_skips_to_the_backup_and_cools_down_primary():
    now = [100.0]
    fake = Fake(k1=too_many(120), k2=GOOD)
    referee = Referee([ONE, TWO], transport=fake, clock=lambda: now[0])
    answer = asyncio.run(referee.ask("prompt", {}, read_json))
    assert answer[1] == 2
    assert [key for _, key, _ in fake.calls] == ["k1", "k2"]
    assert referee._lanes[0].open_until == 220


def test_repeated_429s_cool_down_a_provider_instead_of_hammering_it():
    now = [100.0]
    fake = Fake(k1=[too_many(), too_many(), too_many(), GOOD])
    referee = Referee([ONE], transport=fake, clock=lambda: now[0], crowded_after=(0, 0))

    assert asyncio.run(referee.ask("prompt", {}, read_json)) is None
    assert len(fake.calls) == 3  # one attempt and the two bounded retries
    assert asyncio.run(referee.ask("prompt", {}, read_json)) is None
    assert len(fake.calls) == 3  # the open circuit avoids another burst of 429s
    now[0] += 31
    assert asyncio.run(referee.ask("prompt", {}, read_json))[1] == 1
    assert len(fake.calls) == 4


def test_a_crowded_provider_is_asked_again_after_a_pause():
    fake = Fake(k1=[too_many(), too_many(), GOOD], k2=GOOD)
    referee = Referee([ONE, TWO], transport=fake, crowded_after=(0, 0))
    assert judge(referee).layer == 1
    assert [call[1] for call in fake.calls] == ["k1", "k1", "k1"]
    assert referee._lanes[0].failures == 0


def test_a_provider_that_stays_crowded_gives_way_to_the_next():
    fake = Fake(k1=too_many(), k2=GOOD)
    assert judge(Referee([ONE, TWO], transport=fake, crowded_after=(0, 0))).layer == 2
    assert [call[1] for call in fake.calls] == ["k1"] * 3 + ["k2"]


def test_asking_again_counts_against_the_daily_limit():
    fake = Fake(k1=too_many())
    limited = Provider("one", "https://one.example/v1", "k1", "m1", daily_limit=2)
    judge(Referee([limited], transport=fake, crowded_after=(0, 0)))
    assert len(fake.calls) == 2


def test_a_long_answer_may_take_longer():
    limits = []

    def transport(url, key, body, timeout):
        limits.append(timeout)
        return '{"allowed": true}'

    referee = Referee([ONE], transport=transport)
    asyncio.run(referee.ask("p", {}, read_json))
    asyncio.run(referee.ask("p", {}, read_json, timeout=70))
    assert limits == [60.0, 70]


class Notes:
    """Stands in for the journal."""

    def __init__(self):
        self.calls = []

    def model(self, task, asked, answer, seconds, ok, error=""):
        self.calls.append((task, asked, answer, seconds, ok, error))


def test_every_model_call_is_noted_with_its_time_and_result():
    notes = Notes()
    fake = Fake(k1=RuntimeError("down"), k2=GOOD)
    judge(Referee([ONE, TWO], transport=fake, journal=notes))
    assert [(task, ok, error) for task, _, _, _, ok, error in notes.calls] == [
        ("داوری نقشه", False, "RuntimeError"), ("داوری نقشه", True, "")]
    _, asked, answer, seconds, _, _ = notes.calls[1]
    assert "I rob the bank" in asked and answer == GOOD and seconds >= 0


def test_an_answer_that_cannot_be_used_is_noted_as_a_failure():
    notes = Notes()
    judge(Referee([ONE], transport=Fake(k1="hello"), journal=notes))
    task, _, answer, _, ok, error = notes.calls[0]
    assert (answer, ok) == ("hello", False) and error.startswith("bad answer")


def test_the_judge_waits_as_long_as_the_free_service_needs():
    waited = []
    judge(Referee([ONE], transport=lambda url, key, body, timeout: waited.append(timeout) or GOOD))
    assert waited[0] >= 60


def test_persian_goes_to_the_model_as_it_is(monkeypatch):
    """As \\u codes each letter takes six bytes in place of two, and a server in Iran loses a connection
    to Cloudflare that sends more than about 20 KB."""
    from hergomesh import referee
    sent = []

    class Opener:
        def open(self, request, timeout):
            sent.append(request.data)
            raise URLError("enough")

    monkeypatch.setattr(referee, "_OPENER", Opener())
    body = {"messages": [{"content": "سلام " * 1000 + "\ud800"}]}  # half a letter must not stop the game
    with pytest.raises(URLError):
        http_transport("https://x.example", "k", body, 5)
    assert len(sent[0]) < 10_000 and json.loads(sent[0])["messages"][0]["content"].startswith("سلام سلام")


# --- several keys of one service take turns ---

KEYS = Provider("one", "https://one.example/v1", "k1, k2,k3,k1", "m1")


def refused(code, **headers):
    message = Message()
    for name, value in headers.items():
        message[name.replace("_", "-")] = value
    return HTTPError("u", code, "no", message, None)


def asked(fake):
    return [key for _, key, _ in fake.calls]


def test_the_keys_of_a_provider_take_turns():
    fake = Fake(k1=GOOD, k2=GOOD, k3=GOOD)
    referee = Referee([KEYS], transport=fake)
    for _ in range(4):
        assert judge(referee).layer == 1
    assert asked(fake) == ["k1", "k2", "k3", "k1"]


@pytest.mark.parametrize("code", (401, 402, 403, 429))
def test_a_key_that_is_refused_gives_the_same_request_to_the_next_and_rests(code):
    fake = Fake(k1=refused(code), k2=GOOD, k3=GOOD)
    referee = Referee([KEYS, TWO], transport=fake, clock=lambda: 0.0, crowded_after=(0, 0))
    for _ in range(3):
        assert judge(referee).layer == 1
    assert asked(fake) == ["k1", "k2", "k3", "k2"]


def test_a_key_comes_back_after_its_rest():
    now = [0.0]
    fake = Fake(k1=[refused(429), GOOD], k2=GOOD, k3=GOOD)
    referee = Referee([KEYS], transport=fake, clock=lambda: now[0], crowded_after=(0, 0))
    judge(referee)
    judge(referee)
    now[0] = 31.0
    judge(referee)
    assert asked(fake) == ["k1", "k2", "k3", "k1"]


def test_when_every_key_is_refused_the_next_provider_answers():
    backup = Provider("two", "https://two.example", "other", "m2")
    fake = Fake(k1=refused(401), k2=refused(401), k3=refused(401), other=GOOD)
    referee = Referee([KEYS, backup], transport=fake, clock=lambda: 0.0)
    assert judge(referee).layer == 2
    assert asked(fake) == ["k1", "k2", "k3", "other"]


def test_a_service_that_is_down_is_not_asked_with_every_key():
    backup = Provider("two", "https://two.example", "other", "m2")
    fake = Fake(k1=refused(503), k2=GOOD, k3=GOOD, other=GOOD)
    assert judge(Referee([KEYS, backup], transport=fake)).layer == 2
    assert asked(fake) == ["k1", "other"]


def test_asking_with_the_next_key_counts_against_the_daily_limit():
    limited = Provider("one", "https://one.example/v1", "k1,k2,k3", "m1", daily_limit=2)
    fake = Fake(k1=refused(401), k2=refused(401), k3=GOOD)
    assert judge(Referee([limited], transport=fake)).layer == 3
    assert asked(fake) == ["k1", "k2"]


def test_no_key_is_written_to_the_log(caplog):
    fake = Fake(k1=refused(401), k2=GOOD, k3=GOOD)
    with caplog.at_level("INFO"):
        judge(Referee([KEYS], transport=fake))
    assert "key 1 of 3" in caplog.text and "k1" not in caplog.text
