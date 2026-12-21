from hergomesh.bot import texts
from hergomesh.game.heist import HeistOutcome

NAMES = {1: "Cat", 2: "Fox", 3: "Crow"}


def failed(jailed=(), traitors=()):
    result = HeistOutcome(False, list(NAMES), 600, traitors=list(traitors), jailed=list(jailed))
    return texts.heist_result("the bank", result, NAMES)


def test_one_jailed_member_gets_a_singular_verb():
    one, two = failed(jailed=[1]), failed(jailed=[1, 2])
    assert texts.FELL_ONE.format("Cat") in one
    assert texts.FELL_MANY.format("Cat، Fox") in two
    assert texts.FELL_ONE != texts.FELL_MANY


def test_a_failed_heist_tells_that_someone_sold_the_crew_out_but_not_who():
    assert texts.SOLD_OUT_ONE in failed(traitors=[2])
    assert "Fox" not in failed(traitors=[2])
    assert texts.SOLD_OUT_MANY.format(texts.fa(2)) in failed(traitors=[2, 3])
    assert texts.SOLD_OUT_ONE not in failed()
