"""What goes between the App and the Telegram layer."""

from dataclasses import dataclass


@dataclass
class Button:
    text: str
    data: str | None = None
    url: str | None = None
    query: str | None = None  # choose a chat and open the inline list there with this text
    query_here: str | None = None  # the same, in this chat
    style: str | None = None  # its color: "primary", "success" or "danger"
    page: str | None = None  # the address of the web app, which opens inside Telegram; private chats only


@dataclass
class Send:
    chat_id: int
    text: str
    buttons: tuple = ()  # rows of buttons
    keys: tuple = ()  # rows of keys under the text box; such a message cannot be edited
    note: str | None = None  # what is new in it, for a page that shows the job card by itself


@dataclass
class Edit:
    chat_id: int
    message_id: int
    text: str
    buttons: tuple = ()
    note: str | None = None


@dataclass
class Card:
    """The new text of a card that somebody sent with the inline list. The bot may not be in that chat."""
    inline_id: str
    text: str
    buttons: tuple = ()
    note: str = ""  # the same without names, for the journal


REFUSED = 0  # instead of the number of a `Post`: Telegram answered, and does not take its picture


@dataclass
class Post:
    """A card in the square. Without a message number it is new, with one it replaces that message."""
    chat_id: int
    message_id: int | None
    text: str
    buttons: tuple = ()
    picture: str | None = None  # the id of a file that Telegram has; the text is its caption
    note: str = ""  # the same without names, for the journal


@dataclass
class Doors:
    """Let everybody write in a group, or nobody."""
    chat_id: int
    open: bool


@dataclass
class Document:
    """A file for one person. With `url`, Telegram fetches it from there; else `data` is uploaded."""
    chat_id: int
    name: str
    data: bytes
    caption: str = ""
    url: str | None = None


@dataclass
class Row:
    """One row of the inline list, and the card that a tap on it sends."""
    id: str
    title: str
    hint: str
    text: str
    buttons: tuple


@dataclass
class Offer:
    rows: tuple = ()
    note: str = ""  # why the list is empty


@dataclass
class Roll:
    """One animated Telegram die. Telegram decides its number; sending it returns the number."""
    chat_id: int


@dataclass
class Popup:
    text: str = ""
    alert: bool = True
    after: object = None  # slow work to await once the tap has been answered
    note: str = ""  # what the journal gets instead, when the text is a secret


@dataclass
class Tap:
    player: object
    chat_id: int
    message_id: int | None
    neighborhood_id: int  # of the group where the button is; 0 in private
