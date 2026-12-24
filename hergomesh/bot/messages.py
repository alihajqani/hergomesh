"""What goes between the App and the Telegram layer."""

from dataclasses import dataclass


@dataclass
class Button:
    text: str
    data: str | None = None
    url: str | None = None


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
class Roll:
    """One animated Telegram die. Telegram decides its number; sending it returns the number."""
    chat_id: int


@dataclass
class Popup:
    text: str = ""
    alert: bool = True
    after: object = None  # slow work to await once the tap has been answered


@dataclass
class Tap:
    player: object
    chat_id: int
    message_id: int | None
    neighborhood_id: int  # of the group where the button is; 0 in private
