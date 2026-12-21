from hergomesh.bot import texts
from hergomesh.game import body, missions
from test_controller import Town


def test_daily_missions_are_claimable_once_and_reset_next_utc_day():
    town = Town()
    town.job(20, level=1)
    player = town.player(20)
    assert missions.status(town.store, player["id"], town.now)[0]["progress"] == 1

    town.dm(20, "/missions")
    claim = next(data for data in town.buttons(town.sent[-1]) if data == "claim:play")
    before = town.player(20)["coins"]
    town.tap(20, claim, chat=20)
    assert town.player(20)["coins"] == before + 50
    assert missions.status(town.store, player["id"], town.now)[0]["claimed"]

    town.tap(20, claim, chat=20)
    assert town.player(20)["coins"] == before + 50

    town.now += missions.DAY
    assert missions.status(town.store, player["id"], town.now)[0]["progress"] == 0
    assert not missions.status(town.store, player["id"], town.now)[0]["claimed"]


def test_incomplete_daily_mission_cannot_be_claimed():
    town = Town()
    town.dm(20, "/missions")
    before = town.player(20)["coins"]
    town.tap(20, "claim:play", chat=20)
    assert town.player(20)["coins"] == before
    assert "هنوز آماده نیست" in town.sent[-1].text


def test_daily_progress_is_capped_and_available_only_for_known_goals():
    town = Town()
    town.dm(20, "/start")
    player = town.player(20)
    assert missions.progress(town.store, player["id"], "scout", town.now)
    assert not missions.progress(town.store, player["id"], "scout", town.now)
    assert not missions.progress(town.store, player["id"], "made_up", town.now)
    assert missions.status(town.store, player["id"], town.now)[1]["progress"] == 1


def test_training_and_scouting_advance_their_daily_goals():
    town = Town()
    town.dm(20, "/start")
    player = town.player(20)

    skill = body.skills(town.store, player["id"])[0]
    town.tap(20, f"train:{skill['id']}", chat=20)
    assert missions.status(town.store, player["id"], town.now)[2]["progress"] == 1

    scene_id = town.store.one("SELECT id FROM scenes WHERE hidden=0 ORDER BY id LIMIT 1")["id"]
    town.tap(20, f"scene:{scene_id}", chat=20)
    town.tap(20, "scout", chat=20)
    assert missions.status(town.store, player["id"], town.now)[1]["progress"] == 1


def test_help_is_split_into_short_sections_from_the_first_menu():
    town = Town()
    town.dm(20, "/start")
    welcome = next(message for message in town.sent if message.text.startswith("به شهر"))
    assert len(welcome.text) < 250
    assert texts.KEY_HELP in [key for row in welcome.keys for key in row]

    town.dm(20, "/help")
    overview = town.sent[-1]
    assert overview.text == texts.HELP
    assert {"help:operation", "help:people", "help:group", "help:rules"}.issubset(
        set(town.buttons(overview)))
    town.tap(20, "help:operation", chat=20)
    assert town.sent[-1].text == texts.HELP_SECTIONS["operation"]


def test_bare_persian_commands_open_missions_and_help():
    town = Town()
    town.dm(20, "ماموریت")
    assert town.sent[-1].text.startswith("🎯 کارهای امروز")
    town.dm(20, "راهنما")
    assert town.sent[-1].text == texts.HELP
