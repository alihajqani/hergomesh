"""The three pictures on the cards of the square: an empty seat, got through, caught.

    .venv/bin/python scripts/banners.py draw     # PNG files in strategy.local/banners/; asks nobody
    .venv/bin/python scripts/banners.py upload   # to the owner's chat with the bot, and saves their ids

The server cannot send files (see the design of the square), so this computer sends them once, straight to
Telegram. The bot then needs only the ids, which belong to this bot: another BOT_TOKEN needs a new upload.
The scenes are in `banners/square.html`. Drawing needs Google Chrome.
"""

import asyncio
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hergomesh.bot.square import PICTURES

SCENES = ("seat", "passed", "caught")
SIZE = (1280, 720)
FOLDER = ROOT / "strategy.local" / "banners"


def draw(folder=FOLDER, browser="google-chrome"):
    folder.mkdir(parents=True, exist_ok=True)
    page = (Path(__file__).parent / "banners" / "square.html").as_uri()

    def shoot(scene):
        with tempfile.TemporaryDirectory() as profile:
            subprocess.run([browser, "--headless", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={profile}",
                            "--allow-file-access-from-files", "--virtual-time-budget=2000",
                            f"--window-size={SIZE[0]},{SIZE[1]}", f"--screenshot={folder / scene}.png", f"{page}#{scene}"],
                           check=True, capture_output=True, timeout=60)
    with ThreadPoolExecutor(len(SCENES)) as pool:
        list(pool.map(shoot, SCENES))
    return [folder / f"{scene}.png" for scene in SCENES]


async def upload(bot, owner_id, folder=FOLDER, path=PICTURES):
    """All ids are saved together, or the file stays as it is."""
    from aiogram.types import FSInputFile
    found = {}
    for scene in SCENES:
        sent = await bot.send_photo(owner_id, FSInputFile(folder / f"{scene}.png"), caption=f"میدون: {scene}")
        found[scene] = max(sent.photo, key=lambda size: size.width).file_id
    path.write_text(json.dumps(found, indent=2) + "\n", encoding="utf-8")


async def _upload():
    from aiogram import Bot
    from hergomesh.config import load_config
    config = load_config(ROOT / ".env")
    async with Bot(config.bot_token) as bot:
        await upload(bot, config.owner_id)


if __name__ == "__main__":
    if sys.argv[1:] == ["draw"]:
        print(*draw(), sep="\n")
    elif sys.argv[1:] == ["upload"]:
        asyncio.run(_upload())
        print(f"saved in {PICTURES}")
    else:
        sys.exit(__doc__)
