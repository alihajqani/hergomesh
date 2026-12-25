"""What every test starts with."""

import pytest

from hergomesh.journal import ACTOR


@pytest.fixture(autouse=True)
def nobody_is_acting():
    """In the bot every update has a context of its own; tests that run in one process share theirs."""
    ACTOR.set(None)
