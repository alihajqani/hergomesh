import asyncio
import json

import pytest

from hergomesh.config import Config
from hergomesh.referee import Provider, Referee
from scripts import try_referee


def test_the_trial_reports_every_plan_and_never_prints_the_key():
    def transport(url, api_key, body, timeout):
        return json.dumps({"allowed": True, "kind": "theft", "difficulty": 2,
                           "success_text": "You won", "fail_text": "You lost"})

    provider = Provider("llm1", "https://model.example/v1", "secret-key", "m")
    lines = []
    asyncio.run(try_referee.trial(Referee([provider], transport=transport), lines.append))
    report = "\n".join(lines)
    assert len(try_referee.PLANS) == 30
    assert all(plan in report for plan, _ in try_referee.PLANS)
    assert "You won" in report and "You lost" in report and "median" in report
    refusals_missed = sum(not allowed for _, allowed in try_referee.PLANS)
    assert f"{30 - refusals_missed}/30" in report
    assert "secret-key" not in report


def test_the_trial_sends_nothing_without_the_first_model(monkeypatch):
    config = Config("", None, None, ":memory:", 3,
                    [Provider("llm2", "https://model.example/v1", "k", "m")])
    monkeypatch.setattr(try_referee, "load_config", lambda: config)
    monkeypatch.setattr(try_referee, "Referee", None)  # building one would fail the test
    with pytest.raises(SystemExit, match="LLM_1_URL"):
        try_referee.main()
