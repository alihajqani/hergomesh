"""An action the game does not allow, named by a short code."""


class Refused(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def check_free(player, now):
    """Banned, jailed and hospitalised players cannot act."""
    if player["banned"]:
        raise Refused("banned")
    if player["jail_until"] > now:
        raise Refused("jail")
    if player["hospital_until"] > now:
        raise Refused("hospital")
