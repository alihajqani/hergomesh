"""The dare: a hidden way, a claim, a guard, and a crew between two people. Rules only."""

import pytest

from hergomesh.game import dares
from hergomesh.game.errors import Refused
from hergomesh.store import Store

DAY = 86400
# A Wednesday, 12:00 UTC. The day of the game starts at midnight UTC and the week on Saturday.
TODAY = 20_005
NOW = TODAY * DAY + 43_200
NIMA, SARA, BABAK, MINA = 11, 12, 13, 14
NAMES = {NIMA: "Nima", SARA: "Sara", BABAK: "Babak", MINA: "Mina"}
CHAT = "chat-1"


class Yard:
    """Friends with cards, without Telegram."""

    def __init__(self):
        self.store = Store(":memory:")
        self.now = NOW
        self.cards = 0

    def id(self, who):
        return dares.person(self.store, who)

    def offer(self, who, again=None, chat_type="group"):
        return dares.offer(self.store, who, NAMES[who], chat_type, again, self.now)

    def send(self, who, real="door", claim="door", again=None, chat_type="group", hand=None):
        """The card of this hand is in a chat now."""
        hand = hand or self.offer(who, again, chat_type)
        self.cards += 1
        return dares.played(self.store, f"m{self.cards}", hand.token, hand.slot(real, claim), self.now)

    def guard(self, dare, who, way):
        return dares.place(self.store, dare, who, NAMES[who], way, self.now)

    def round(self, attacker, rival, caught=True, **options):
        """A whole round in a chat of two."""
        dare = self.send(attacker, chat_type="private", **options)
        self.guard(dare, rival, "door" if caught else "roof")
        return dare

    def card(self, dare):
        return dares.card(self.store, dare)

    def crew(self, who):
        return dares.crew(self.store, self.id(who), self.now)


@pytest.fixture
def yard():
    return Yard()


def refused(code, action, *args):
    with pytest.raises(Refused) as error:
        action(*args)
    assert error.value.code == code


# ---- the hand and the card

def test_a_hand_has_one_row_for_each_claim_and_way(yard):
    hand = yard.offer(NIMA)
    assert len(hand.rows) == 9 and len({(row.claim, row.real) for row in hand.rows}) == 9
    assert sorted(row.slot for row in hand.rows) == list(range(9))


def test_the_place_of_a_row_does_not_tell_the_way(yard):
    """A client can read the slot in the button, so it must mean something else in each hand."""
    slots = {yard.offer(NIMA).slot("door", "door") for _ in range(60)}
    assert len(slots) > 3


def test_a_card_that_arrives_twice_is_one_card(yard):
    """Telegram tells of the card, and then a tap comes from it."""
    hand = yard.offer(NIMA)
    first = dares.played(yard.store, "m", hand.token, 3, NOW)
    assert dares.played(yard.store, "m", hand.token, 3, NOW + 5) == first


@pytest.mark.parametrize("token, slot", [("nothing", 0), (None, 9), (None, -1)])
def test_a_card_of_no_hand_does_not_exist(yard, token, slot):
    assert dares.played(yard.store, "m", token or yard.offer(NIMA).token, slot, NOW) is None


# ---- the round

def test_in_a_chat_of_two_the_guard_decides_at_once(yard):
    dare = yard.send(NIMA, real="window", claim="door", chat_type="private")
    yard.guard(dare, SARA, "door")
    card = yard.card(dare)
    assert card.state == "passed" and card.real == "window" and card.guard == "door"
    assert (yard.crew(NIMA), yard.crew(SARA)) == (11, 9) and card.score == (1, 0)


def test_the_right_guard_wins_two(yard):
    yard.round(NIMA, SARA, caught=True)
    assert (yard.crew(NIMA), yard.crew(SARA)) == (8, 12)


def test_blind_play_gives_both_sides_the_same():
    """The attacker gets through twice in three rounds, for 1; the guard is right once, for 2."""
    assert 2 * dares.PASSED == 1 * dares.CAUGHT


def test_in_a_group_the_result_waits_one_minute_and_stays_a_secret(yard):
    dare = yard.send(NIMA)
    yard.guard(dare, SARA, "door")
    card = yard.card(dare)
    assert card.state == "guarded" and card.real is None and card.guard is None
    assert dares.due(yard.store, NOW + 59) == [] and dares.due(yard.store, NOW + 60) == [dare]
    dares.close(yard.store, dare, NOW + 60)
    assert yard.card(dare).state == "caught"


def test_an_unknown_chat_counts_as_a_group(yard):
    """Some clients do not say where a card goes. Then the others get their minute."""
    dare = yard.send(NIMA, chat_type=None)
    yard.guard(dare, SARA, "door")
    assert yard.card(dare).state == "guarded"


def test_two_taps_in_a_row_count_once(yard):
    dare = yard.send(NIMA, chat_type="private")
    assert yard.guard(dare, SARA, "door") is True
    assert yard.guard(dare, SARA, "door") is False and yard.guard(dare, SARA, "roof") is False
    assert yard.crew(SARA) == 12 and yard.card(dare).guard == "door"


def test_the_guard_does_not_move_while_the_others_vote(yard):
    dare = yard.send(NIMA)
    yard.guard(dare, SARA, "roof")
    assert yard.guard(dare, SARA, "door") is False
    dares.close(yard.store, dare, NOW + 60)
    assert yard.card(dare).guard == "roof"


def test_closing_twice_moves_the_crew_once(yard):
    """Two ticks may overlap."""
    dare = yard.send(NIMA)
    yard.guard(dare, SARA, "door")
    dares.close(yard.store, dare, NOW + 60)
    dares.close(yard.store, dare, NOW + 63)
    assert yard.crew(SARA) == 12


def test_closing_before_its_time_does_nothing(yard):
    dare = yard.send(NIMA)
    yard.guard(dare, SARA, "door")
    dares.close(yard.store, dare, NOW + 30)
    assert yard.card(dare).state == "guarded"


def test_nobody_guards_against_themselves(yard):
    refused("dare_own", yard.guard, yard.send(NIMA), NIMA, "door")


def test_a_third_person_comes_too_late(yard):
    dare = yard.send(NIMA)
    yard.guard(dare, SARA, "door")
    refused("dare_taken", yard.guard, dare, BABAK, "roof")
    dares.close(yard.store, dare, NOW + 60)
    refused("dare_over", yard.guard, dare, BABAK, "roof")


def test_after_a_day_nobody_dared(yard):
    dare = yard.send(NIMA)
    assert dares.due(yard.store, NOW + DAY - 1) == []
    dares.close(yard.store, dare, NOW + DAY)
    assert yard.card(dare).state == "expired" and yard.crew(NIMA) == 10
    refused("dare_over", yard.guard, dare, SARA, "door")


def test_a_card_that_is_first_heard_of_after_its_day_is_over(yard):
    """Without the feedback of Telegram, the first tap is the first the game hears of a card."""
    hand = yard.offer(NIMA)
    dare = dares.played(yard.store, "m", hand.token, 0, NOW + DAY + 5)
    assert dares.due(yard.store, NOW + DAY + 5) == [dare]


# ---- votes

def test_votes_count_once_and_can_change(yard):
    dare = yard.send(NIMA)
    dares.vote(yard.store, dare, yard.id(BABAK), True)
    dares.vote(yard.store, dare, yard.id(MINA), True)
    dares.vote(yard.store, dare, yard.id(MINA), False)
    assert yard.card(dare).votes == (1, 1)


def test_the_two_of_the_round_do_not_vote(yard):
    dare = yard.send(NIMA)
    dares.vote(yard.store, dare, yard.id(SARA), True)
    yard.guard(dare, SARA, "door")
    assert yard.card(dare).votes == (0, 0)  # who takes the guard takes the vote back
    refused("dare_vote", dares.vote, yard.store, dare, yard.id(SARA), True)
    refused("dare_vote", dares.vote, yard.store, dare, yard.id(NIMA), True)


def test_a_finished_card_takes_no_votes(yard):
    refused("dare_over", dares.vote, yard.store, yard.round(NIMA, SARA), yard.id(BABAK), True)


# ---- the crew

@pytest.mark.parametrize("friday, saturday", [(0, 10), (4, 10), (10, 10), (12, 12), (31, 31)])
def test_on_saturday_nobody_has_fewer_than_ten_and_nobody_loses_any(yard, friday, saturday):
    last, first = (TODAY + 3) * DAY - 1, (TODAY + 3) * DAY
    assert (last // DAY) % 7 == 1 and (first // DAY) % 7 == 2  # 1970-01-01 was a Thursday
    dares.add_crew(yard.store, yard.id(NIMA), friday - 10, yard.now)
    yard.now = last
    assert yard.crew(NIMA) == friday
    yard.now = first
    assert yard.crew(NIMA) == saturday
    dares.add_crew(yard.store, yard.id(NIMA), -3, yard.now)
    assert yard.crew(NIMA) == saturday - 3  # counted from the new number


def test_nobody_loses_more_than_three_a_day_to_the_same_person(yard):
    for _ in range(3):
        last = yard.round(NIMA, SARA)
    assert (yard.crew(NIMA), yard.crew(SARA)) == (7, 13)
    assert yard.card(last).moved == 0 and yard.card(last).score == (0, 6)  # the score goes on
    yard.round(NIMA, BABAK)
    assert yard.crew(NIMA) == 5  # another person may still win
    yard.now += DAY
    yard.round(NIMA, SARA)
    assert yard.crew(NIMA) == 3


def test_the_limit_counts_both_roles(yard):
    yard.round(NIMA, SARA)  # Sara takes 2 as the guard
    for _ in range(3):
        yard.round(SARA, NIMA, caught=False)  # and 1 as the attacker
    assert yard.crew(NIMA) == 7


def test_a_crew_never_goes_below_zero(yard):
    for rival in range(100, 107):
        NAMES[rival] = "x"
        yard.round(NIMA, rival)
    assert yard.crew(NIMA) == 0


# ---- the revenge

def test_a_revenge_is_only_for_the_rival_of_that_card(yard):
    dare = yard.send(NIMA, again=yard.round(NIMA, SARA))
    refused("dare_not_yours", yard.guard, dare, BABAK, "door")
    dares.vote(yard.store, dare, yard.id(BABAK), True)  # but anybody votes
    assert yard.guard(dare, SARA, "door") is True


def test_the_button_of_somebody_elses_card_makes_an_open_card(yard):
    dare = yard.send(BABAK, again=yard.round(NIMA, SARA))
    assert yard.guard(dare, MINA, "door") is True


@pytest.mark.parametrize("again", [0, 999, -1])
def test_a_revenge_for_no_card_is_an_open_card(yard, again):
    assert yard.offer(NIMA, again=again).targeted is False


def test_an_unfinished_card_has_no_revenge(yard):
    assert yard.offer(NIMA, again=yard.send(NIMA)).targeted is False


def test_a_rival_is_named_only_after_a_tap_in_the_same_chat(yard):
    first = yard.round(NIMA, SARA)
    dares.tapped(yard.store, first, CHAT)
    there, elsewhere = yard.send(NIMA, again=first), yard.send(NIMA, again=first)
    assert yard.card(there).rival is None
    dares.tapped(yard.store, there, CHAT)
    dares.tapped(yard.store, elsewhere, "chat-2")
    assert yard.card(there).rival == "Sara" and yard.card(elsewhere).rival is None
    yard.guard(elsewhere, SARA, "door")  # her own tap: the people of that chat see her
    assert yard.card(elsewhere).rival == "Sara"


def test_the_card_tells_how_often_the_attacker_was_honest(yard):
    yard.round(NIMA, SARA)
    yard.round(NIMA, SARA, claim="roof")
    assert yard.card(yard.send(NIMA)).past == (2, 1)


# ---- the white flag

def test_a_flag_before_the_result_ends_the_round_without_points(yard):
    dare = yard.send(NIMA)
    yard.guard(dare, SARA, "door")
    dares.flag(yard.store, dare, SARA, "Sara", NOW)
    dares.close(yard.store, dare, NOW + 60)
    card = yard.card(dare)
    assert card.state == "peace" and card.flagged == "Sara" and yard.crew(SARA) == 10


def test_the_attacker_may_take_a_card_back(yard):
    dare = yard.send(NIMA)
    dares.flag(yard.store, dare, NIMA, "Nima", NOW)
    refused("dare_over", yard.guard, dare, SARA, "door")


def test_a_stranger_has_no_flag_to_raise(yard):
    refused("dare_flag", dares.flag, yard.store, yard.send(NIMA), BABAK, "Babak", NOW)
    refused("dare_flag", dares.flag, yard.store, yard.round(NIMA, SARA), BABAK, "Babak", NOW)


def test_a_flag_after_the_result_keeps_the_result(yard):
    dare = yard.round(NIMA, SARA)
    dares.flag(yard.store, dare, NIMA, "Nima", NOW)
    card = yard.card(dare)
    assert card.state == "caught" and card.flagged == "Nima" and yard.crew(SARA) == 12


def test_after_a_flag_the_other_one_cannot_aim_at_this_person(yard):
    first = yard.round(NIMA, SARA)
    dares.flag(yard.store, first, SARA, "Sara", NOW)
    assert yard.offer(NIMA, again=first).targeted is False
    yard.send(SARA, again=first)  # she starts again herself
    assert yard.offer(NIMA, again=first).targeted is True


def test_who_guards_against_an_old_rival_has_started_again(yard):
    first = yard.round(NIMA, SARA)
    dares.flag(yard.store, first, SARA, "Sara", NOW)
    yard.round(NIMA, SARA)
    assert yard.offer(NIMA, again=first).targeted is True


def test_an_expired_card_has_no_flag(yard):
    dare = yard.send(NIMA)
    dares.close(yard.store, dare, NOW + DAY)
    refused("dare_over", dares.flag, yard.store, dare, NIMA, "Nima", NOW + DAY)


# ---- what a card still has to show

def test_a_change_waits_until_it_was_shown(yard):
    dare = yard.send(NIMA)
    assert dares.waiting(yard.store, NOW) == []  # the card arrived as it is
    yard.guard(dare, SARA, "door")
    assert dares.waiting(yard.store, NOW) == [dare]
    dares.shown(yard.store, dare, yard.card(dare).version, True, NOW)
    assert dares.waiting(yard.store, NOW + 100) == []


def test_votes_change_a_card_at_most_every_ten_seconds(yard):
    dare = yard.send(NIMA)
    dares.vote(yard.store, dare, yard.id(BABAK), True)
    dares.shown(yard.store, dare, yard.card(dare).version, True, NOW)
    dares.vote(yard.store, dare, yard.id(MINA), True)
    assert dares.waiting(yard.store, NOW + 9) == [] and dares.waiting(yard.store, NOW + 10) == [dare]
    yard.guard(dare, SARA, "door")
    assert dares.waiting(yard.store, NOW) == [dare]  # but a guard is shown at once


def test_the_same_vote_again_changes_nothing(yard):
    dare = yard.send(NIMA)
    dares.vote(yard.store, dare, yard.id(BABAK), True)
    before = yard.card(dare).version
    dares.vote(yard.store, dare, yard.id(BABAK), True)
    assert yard.card(dare).version == before


def test_what_changes_during_an_edit_is_shown_later(yard):
    dare = yard.send(NIMA)
    dares.vote(yard.store, dare, yard.id(BABAK), True)
    version = yard.card(dare).version
    dares.showing(yard.store, dare, NOW)
    dares.vote(yard.store, dare, yard.id(MINA), True)
    dares.shown(yard.store, dare, version, True, NOW)
    assert dares.waiting(yard.store, NOW + 9) == [] and dares.waiting(yard.store, NOW + 10) == [dare]


@pytest.mark.parametrize("arrived", [True, False])
def test_a_guard_during_an_edit_is_shown_next(yard, arrived):
    dare = yard.send(NIMA)
    dares.vote(yard.store, dare, yard.id(BABAK), True)
    version = yard.card(dare).version
    dares.showing(yard.store, dare, NOW)
    assert dares.only_votes(yard.store, dare)
    yard.guard(dare, SARA, "door")
    dares.shown(yard.store, dare, version, arrived, NOW)
    assert dares.waiting(yard.store, NOW) == [dare] and not dares.only_votes(yard.store, dare)


def test_a_refused_edit_is_tried_less_and_less_often_and_then_never(yard):
    dare, now, gaps = yard.round(NIMA, SARA), NOW, []
    while dares.waiting(yard.store, now + 20_000):
        dares.shown(yard.store, dare, yard.card(dare).version, False, now)
        gap = next((g for g in range(20_000) if dares.waiting(yard.store, now + g)), None)
        if gap is None:
            break
        gaps.append(gap)
        now += gap
    assert len(gaps) == 9 and gaps == sorted(gaps) and gaps[0] < 60 < 1800 < gaps[-1]


# ---- privacy

def test_names_are_forgotten_two_days_after_the_end(yard):
    dare, open_card = yard.round(NIMA, SARA), yard.send(BABAK)
    dares.forget(yard.store, NOW + 2 * DAY - 1)
    assert yard.card(dare).attacker == "Nima"
    dares.forget(yard.store, NOW + 2 * DAY)
    assert yard.card(dare).attacker is None and yard.card(open_card).attacker == "Babak"
    left = "".join(str(tuple(row)) for table in ("dares", "dare_hands", "dare_people")
                   for row in yard.store.all(f"SELECT * FROM {table}"))
    assert "Nima" not in left and "Sara" not in left


def test_a_card_without_names_is_not_shown_again(yard):
    dare = yard.round(NIMA, SARA)
    dares.forget(yard.store, NOW + 2 * DAY)
    assert dares.waiting(yard.store, NOW + 3 * DAY) == []


@pytest.mark.parametrize("name, shown", [
    ("  علی \n رضا ", "علی رضا"), ("Ali @spam_bot", "Ali"), ("buy t.me/xyz now", "buy now"),
    ("shop.store", "shop store"), ("0912 345 6789", None), ("\u202eevil\u202c", "evil"), ("", None),
    ("\u3164", None), ("می‌لاد", "می‌لاد"), ("x" * 60, "x" * 24), ("🔥", "🔥")])
def test_a_telegram_name_is_cleaned(name, shown):
    assert dares.clean_name(name) == shown


# ---- after a restart

def test_an_ended_card_gets_two_more_minutes_after_a_restart(yard):
    """Telegram keeps the taps of the time when the bot was off."""
    old, fresh = yard.send(NIMA), None
    yard.now += DAY - 1000
    fresh = yard.send(BABAK)
    back = NOW + DAY + 500
    dares.wait_for_taps(yard.store, back)
    assert dares.due(yard.store, back + 119) == [] and dares.due(yard.store, back + 120) == [old]
    assert fresh in dares.due(yard.store, yard.now + DAY)


# ---- a private word for a caught attacker

def test_a_caught_attacker_hears_of_it_once_a_day_by_day(yard):
    player = yard.store.create_player(NIMA, "Cat", 0)
    yard.store.run("UPDATE players SET dm=1 WHERE id=?", player["id"])
    dare = yard.round(NIMA, SARA)  # 15:30 in Tehran
    assert dares.to_nudge(yard.store, NOW + 599) == []
    assert dares.to_nudge(yard.store, NOW + 600) == [(NIMA, dare)]
    yard.now += 700
    yard.round(NIMA, BABAK)
    assert dares.to_nudge(yard.store, NOW + 2000) == []  # one a day


@pytest.mark.parametrize("hour, minute, heard", [(8, 59, False), (9, 0, True), (22, 59, True), (23, 0, False), (3, 0, False)])
def test_no_private_word_at_night(yard, hour, minute, heard):
    player = yard.store.create_player(NIMA, "Cat", 0)
    yard.store.run("UPDATE players SET dm=1 WHERE id=?", player["id"])
    at = TODAY * DAY + hour * 3600 + minute * 60 - dares.TEHRAN
    yard.now = at - 1000
    yard.round(NIMA, SARA)
    assert bool(dares.to_nudge(yard.store, at)) is heard


def test_who_already_answered_or_does_not_want_to_hear_is_left_alone(yard):
    def player(tg_id, **values):
        row = yard.store.create_player(tg_id, f"n{tg_id}", 0)
        yard.store.run("UPDATE players SET dm=? WHERE id=?", values.get("dm", 1), row["id"])
        return row["id"]

    from hergomesh.game import watch
    player(NIMA), player(BABAK, dm=0)
    watch.toggle_quiet(yard.store, player(MINA))
    first = yard.round(NIMA, SARA)
    yard.round(BABAK, SARA), yard.round(MINA, SARA)
    yard.round(SARA, NIMA)  # Sara was caught, but she has never started the bot
    yard.now += 60
    yard.send(NIMA, again=first)
    assert dares.to_nudge(yard.store, NOW + 700) == []


def test_nobody_is_called_back_into_a_quarrel_with_a_white_flag(yard):
    row = yard.store.create_player(NIMA, "Cat", 0)
    yard.store.run("UPDATE players SET dm=1 WHERE id=?", row["id"])
    dares.flag(yard.store, yard.round(NIMA, SARA), SARA, "Sara", NOW)
    assert dares.to_nudge(yard.store, NOW + 700) == []


# ---- the measure

def test_the_revenge_rate_counts_cards_whose_day_is_over(yard):
    answered, ignored = yard.round(NIMA, SARA), yard.round(BABAK, MINA)
    yard.now += 3600
    yard.send(NIMA, again=answered)
    assert dares.rate(yard.store, yard.now) is None  # nobody knows yet
    assert dares.rate(yard.store, NOW + DAY) == (50, 2)


def test_only_the_loser_takes_revenge_and_only_within_a_day(yard):
    first, second = yard.round(NIMA, SARA), yard.round(BABAK, MINA)
    yard.now += 60
    yard.send(SARA, again=first)  # the winner wants more
    yard.now = NOW + DAY + 1
    yard.send(BABAK, again=second)  # too late
    assert dares.rate(yard.store, NOW + 3 * DAY) == (0, 2)


def test_a_revenge_without_the_button_counts_too(yard):
    """The loser writes the name of the bot again, and the same rival takes the card."""
    yard.round(NIMA, SARA)
    yard.now += 60
    yard.round(NIMA, SARA, caught=False)
    assert dares.rate(yard.store, NOW + 2 * DAY) == (50, 2)


def test_the_numbers_of_all_cards(yard):
    yard.round(NIMA, SARA)
    yard.send(BABAK)
    assert dares.numbers(yard.store) == {"cards": 2, "finished": 1, "people": 3}


# ---- speed

def test_what_every_tick_asks_does_not_read_all_cards(yard):
    """The bot asks this every three seconds, with all cards of all time in the table."""
    plans = []

    class Watched:
        def all(self, sql, *args):
            plans.extend(row[3] for row in yard.store.all(f"EXPLAIN QUERY PLAN {sql}", *args))
            return yard.store.all(sql, *args)

        def tx(self):
            return yard.store.tx()

    for question in (dares.waiting, dares.due, dares.to_nudge):
        question(Watched(), NOW)
    assert plans and not [plan for plan in plans if plan.startswith("SCAN")]
