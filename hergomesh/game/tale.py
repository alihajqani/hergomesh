"""A plan told beat by beat.

The model writes, for each obstacle, a line for when it goes well and an ending for when it does
not, and it does not know what the code will accept. The code puts them together, so the story
never contradicts the ticks, and the dice fall at the obstacle where it can still go either way.
What comes after the dice is always a whole ending: the player must know how it went.
"""

from dataclasses import dataclass, field

STUCK = "ولی سر «{}» همه‌چی به هم ریخت و دستش خالی موند."  # when the model left out an ending
NOISE = "سر «{}» سروصدا بلند شد."
THROUGH = "با این حال کار رو تموم کرد، ولی سروصداش به گوش پلیس رسید."


@dataclass
class Telling:
    """What is told above the dice, and how the whole story goes in each case."""
    open: str = ""
    told: dict = field(default_factory=dict)  # obstacle -> its line, above the dice, in the order of the story
    before: str = ""
    win: str = ""
    lose: str = ""
    near: str = ""
    turn: int | None = None  # the obstacle where the dice fall


def _join(*parts) -> str:
    """Sentences in one paragraph; a line without an end gets a full stop."""
    parts = [part.strip() for part in parts if part and part.strip()]
    return " ".join(part if part[-1] in ".!؟?…»" else f"{part}." for part in parts)


def tell(tale, marks, siren, getaway=()) -> Telling:
    """`tale` is what the model wrote, `marks` how each obstacle goes, `siren` the story of a plan
    that misses by one. The lines stand in the order of the events, which is not that of the card.
    The model sometimes drives off before the bags are lifted, so the `getaway` obstacles come last."""
    order = [index for index in tale["lines"] if index < len(marks)]
    order += [index for index in range(len(marks)) if index not in order]
    order.sort(key=lambda index: index in getaway)  # the rest keeps its order
    unsolved = [index for index in order if marks[index].state != "solved"]
    turn = unsolved[0] if unsolved else order[-1]

    def line(index, well):
        return tale["lines"].get(index, ("", ""))[0 if well else 1]

    told = {index: _join(line(index, True)) for index in order[:order.index(turn)] if line(index, True)}
    opening = _join(tale["open"])
    before = _join(opening, *told.values())
    if unsolved:  # won, but this is why the police come
        win = _join(before, tale["noisy"] or f"{NOISE.format(marks[turn].name)} {THROUGH}")
    else:
        win = _join(before, line(turn, True), tale["end"])
    lose = _join(before, line(turn, False) or STUCK.format(marks[turn].name))
    return Telling(opening, told, before, win, lose, _join(before, line(turn, True), siren), turn)
