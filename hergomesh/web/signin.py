"""Who opened the page. Telegram signs that with the token of the bot, so nobody can pretend.

https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app
"""

import hashlib
import hmac
import json
from urllib.parse import parse_qsl

VALID = 2 * 86400  # seconds that a page can stay open
EARLY = 300  # how far the clock of Telegram may be ahead


def check(data, token, now) -> int | None:
    """The Telegram id in the signed data, or None."""
    fields = dict(parse_qsl(data, keep_blank_values=True))
    given = fields.pop("hash", "")
    lines = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    right = hmac.new(secret, lines.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(right.encode(), given.encode()):
        return None
    try:
        age = now - int(fields["auth_date"])
        user = json.loads(fields["user"])["id"]
    except (KeyError, ValueError, TypeError):
        return None
    return user if type(user) is int and -EARLY <= age <= VALID else None
