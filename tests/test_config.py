import pytest

from hergomesh.config import Config, load_config

FILE = """# comment
BOT_TOKEN="from-file"
export OWNER_ID=42
NEWS_CHANNEL_ID=-100500  # the city channel
LLM_1_URL=https://one.example/v1
LLM_1_KEY='k#1'
LLM_1_MODEL=m1
LLM_2_URL=https://two.example
LLM_2_KEY=
LLM_2_MODEL=m2
"""


def test_env_file_and_environment_merge(tmp_path):
    path = tmp_path / ".env"
    path.write_text(FILE)
    config = load_config(path, {"BOT_TOKEN": "from-environment"})
    assert config.bot_token == "from-environment"
    assert (config.owner_id, config.news_channel_id) == (42, -100500)
    assert (config.db_path, config.llm_concurrency) == ("hergomesh.db", 3)


def test_a_provider_missing_a_value_is_left_out(tmp_path):
    path = tmp_path / ".env"
    path.write_text(FILE)
    (first,) = load_config(path, {}).providers
    assert (first.name, first.api_key, first.disable_thinking, first.daily_limit) == (
        "llm1", "k#1", True, None)


def test_the_paid_provider_has_a_daily_limit():
    env = {"LLM_2_URL": "u", "LLM_2_KEY": "k", "LLM_2_MODEL": "m"}
    (paid,) = load_config("/nonexistent/.env", env).providers
    assert (paid.name, paid.daily_limit) == ("llm2", 1500)
    (paid,) = load_config("/nonexistent/.env", env | {"LLM_2_DAILY_LIMIT": "10",
                                                     "LLM_2_DISABLE_THINKING": "0"}).providers
    assert (paid.daily_limit, paid.disable_thinking) == (10, False)


def test_logs_go_to_a_folder_that_can_be_moved(tmp_path):
    assert load_config(tmp_path / "none", {}).log_dir == "logs"
    assert load_config(tmp_path / "none", {"LOG_DIR": "/var/log/city"}).log_dir == "/var/log/city"


def test_the_web_app_is_off_until_it_has_an_address(tmp_path):
    config = load_config(tmp_path / "none", {})
    assert (config.web_url, config.web_host, config.web_port) == ("", "127.0.0.1", 8080)
    config = load_config(tmp_path / "none", {"WEB_URL": "https://city.example/", "WEB_PORT": "9000"})
    assert (config.web_url, config.web_port) == ("https://city.example/", 9000)


def test_the_daily_copies_have_a_folder_unless_nobody_asked(tmp_path):
    assert load_config(tmp_path / "none", {}).backup_dir == "backups"
    assert load_config(tmp_path / "none", {"BACKUP_DIR": "/mnt/safe"}).backup_dir == "/mnt/safe"
    assert Config("42:TEST", None, None, "city.db", 3, []).backup_dir == ""  # so that no test writes there


def test_the_square_is_off_until_it_has_a_group(tmp_path):
    config = load_config(tmp_path / "none", {})
    assert (config.square_chat_id, config.square_link) == (None, "")
    config = load_config(tmp_path / "none", {"SQUARE_CHAT_ID": "-1007", "SQUARE_LINK": "https://t.me/+abc"})
    assert (config.square_chat_id, config.square_link) == (-1007, "https://t.me/+abc")


@pytest.mark.parametrize("link", ["t.me/+abc", "http://t.me/x", "https://example.com/x"])
def test_a_wrong_way_into_the_square_stops_the_start(tmp_path, link):
    with pytest.raises(SystemExit, match="SQUARE_LINK"):
        load_config(tmp_path / "none", {"SQUARE_LINK": link})
