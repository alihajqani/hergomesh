"""Stand-ins for dice and the model, so that tests are exact."""

import asyncio
import json

from hergomesh.referee import Verdict


class Dice:
    """A random source that returns the given numbers, then zeros.

    Every roll is two dice. Without numbers they show 4 and 5 (a total of 9, which wins at 25%
    or more); Dice(a, b) makes them show a + 1 and b + 1, so Dice(5, 5) is a double six.
    """

    def __init__(self, *numbers):
        self.numbers = list(numbers)
        self.second = False  # the next die without a number is the second of a pair

    def randrange(self, *args):
        if self.numbers:
            value = self.numbers.pop(0)
        elif args == (6,):
            value, self.second = 3 + self.second, not self.second
        else:
            value = 0
        return args[0] + value if len(args) == 2 else value

    def choice(self, items):
        return items[0]


class FakeReferee:
    def __init__(self, difficulty=2, kind="theft", allowed=True, story=None, during=None):
        self.verdict = Verdict(allowed, kind, difficulty, "It worked!", "It failed!", layer=1)
        self.story = story
        self.during = during
        self.plans = []
        self.answers = []  # what the model would answer to `ask`, as objects; none: no model
        self.asked = []
        self.options = []

    async def ask(self, prompt, facts, parse, **options):
        self.asked.append((prompt, facts))
        self.options.append(options)
        await asyncio.sleep(0)
        if self.during:
            self.during()
        if not self.answers:
            return None
        answer = self.answers.pop(0)
        return parse(answer if isinstance(answer, str) else json.dumps(answer)), 1

    async def judge(self, plan, actor, target=None):
        self.plans.append((plan, actor, target))
        if self.during:
            self.during()
        return self.verdict

    async def narrate(self, task, facts):
        self.plans.append((task, facts))
        return self.story
