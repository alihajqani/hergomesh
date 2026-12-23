import asyncio

from fakes import FakeReferee
from hergomesh.game import world
from hergomesh.store import Store
from scripts import try_operations as trial


def test_every_trial_scene_and_thing_exists_and_the_careful_plan_could_win():
    store = Store(":memory:")
    world.seed(store)
    for title, things, *plans in trial.FINALS:
        seeds, me, job = trial.prepared(title, things)
        assert len(plans) == 3 and len(trial.operations.listed(seeds, job)) == len(job.card["obstacles"]), title


def test_without_a_model_the_trial_says_so_and_does_not_pass():
    lines = []
    assert asyncio.run(trial.run(FakeReferee(), lines.append)) == trial.INCONCLUSIVE
    assert "no model answered" in "\n".join(lines)


def test_the_gate_compares_careful_with_lazy():
    assert trial.better([(0, 4), (1, 4), (2, 2)]) == 2


def test_scenes_without_an_answer_fail_the_model_only_if_they_could_not_save_it():
    assert trial.verdict(won=9, unanswered=1) == trial.PASSED
    assert trial.verdict(won=8, unanswered=0) == trial.NOT_PASSED
    assert trial.verdict(won=8, unanswered=1) == trial.INCONCLUSIVE
    assert trial.verdict(won=6, unanswered=2) == trial.NOT_PASSED


def test_the_trial_asks_again_when_the_service_does_not_answer():
    class Flaky(FakeReferee):
        async def ask(self, *args, **options):
            calls.append(options)
            return ({"allowed": True}, 1) if len(calls) == 3 else None

    calls = []
    patient = trial.Patient(Flaky, pause=0)
    assert asyncio.run(patient.ask("prompt", {}, None, timeout=60)) == ({"allowed": True}, 1)
    assert calls == [{"timeout": 60}] * 3 and (patient.asked, patient.unanswered) == (3, 2)
    calls[:] = [1] * 5
    assert asyncio.run(patient.ask("prompt", {}, None)) is None
