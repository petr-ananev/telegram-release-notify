import json

import pytest

from core.config import Config, load_config, save_config, update_settings


def test_settings_json_has_priority_over_env(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "env-token")
    monkeypatch.setenv("CHAT_ID", "env-chat")
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"bot_token": "json-token"}), encoding="utf-8")

    cfg = load_config(path=p, load_env_file=False)

    assert cfg.bot_token == "json-token"   # json приоритетнее
    assert cfg.chat_id == "env-chat"       # отсутствующий ключ — из env


def test_env_fallback_when_no_settings_file(tmp_path, monkeypatch):
    monkeypatch.setenv("JIRA_HOST", "jira.example.com")
    monkeypatch.setenv("JIRA_QA_TESTERS", "u1, u2 ,u3")

    cfg = load_config(path=tmp_path / "missing.json", load_env_file=False)

    assert cfg.jira_host == "jira.example.com"
    assert cfg.qa_testers == ["u1", "u2", "u3"]


def test_corrupt_settings_file_ignored(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "env-token")
    p = tmp_path / "settings.json"
    p.write_text("{not json", encoding="utf-8")

    cfg = load_config(path=p, load_env_file=False)

    assert cfg.bot_token == "env-token"


def test_numeric_chat_id_coerced_to_string(tmp_path, monkeypatch):
    monkeypatch.delenv("CHAT_ID", raising=False)
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"chat_id": -1001234567890, "bot_token": "abc"}),
                 encoding="utf-8")

    cfg = load_config(path=p, load_env_file=False)

    assert cfg.chat_id == "-1001234567890"
    assert cfg.bot_token == "abc"


def test_qa_testers_from_json_are_stripped(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"qa_testers": ["alice ", " bob", ""]}),
                 encoding="utf-8")

    cfg = load_config(path=p, load_env_file=False)

    assert cfg.qa_testers == ["alice", "bob"]


def test_save_and_load_roundtrip(tmp_path):
    p = tmp_path / "sub" / "settings.json"
    cfg = Config(bot_token="t", chat_id="c", jira_host="h",
                 jira_username="u", jira_password="p",
                 qa_testers=["a", "b"], qa_lead="lead",
                 telegram_proxy="socks5://x:1080")

    save_config(cfg, path=p)
    loaded = load_config(path=p, load_env_file=False)

    assert loaded == cfg


def test_is_valid():
    assert not Config().is_valid()
    assert Config(bot_token="t", chat_id="c", jira_host="h",
                  jira_username="u", jira_password="p").is_valid()


def test_gitlab_fields_from_json(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({
        "gitlab_host": "gitlab.example.com",
        "gitlab_token": "glpat-xxx",
        "gitlab_project": "group/repo",
    }), encoding="utf-8")

    cfg = load_config(path=p, load_env_file=False)

    assert cfg.gitlab_host == "gitlab.example.com"
    assert cfg.gitlab_token == "glpat-xxx"
    assert cfg.gitlab_project == "group/repo"


def test_gitlab_fields_from_env(tmp_path, monkeypatch):
    monkeypatch.setenv("GITLAB_HOST", "gitlab.env.com")
    monkeypatch.setenv("GITLAB_TOKEN", "env-token")
    monkeypatch.setenv("GITLAB_PROJECT", "42")

    cfg = load_config(path=tmp_path / "missing.json", load_env_file=False)

    assert cfg.gitlab_host == "gitlab.env.com"
    assert cfg.gitlab_token == "env-token"
    assert cfg.gitlab_project == "42"


def test_gitlab_ready():
    assert not Config().gitlab_ready()
    assert not Config(gitlab_host="h", gitlab_token="t").gitlab_ready()
    assert Config(gitlab_host="h", gitlab_token="t",
                  gitlab_project="p").gitlab_ready()


def test_gitlab_fields_do_not_affect_is_valid():
    base = Config(bot_token="t", chat_id="c", jira_host="h",
                  jira_username="u", jira_password="p")
    assert base.is_valid()
    assert Config(gitlab_host="h").is_valid() is False


def test_ui_prefs_defaults(tmp_path):
    cfg = load_config(path=tmp_path / "missing.json", load_env_file=False)
    assert cfg.theme == "blue"
    assert cfg.last_input_mode == "manual"


def test_ui_prefs_from_json(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"theme": "olive", "last_input_mode": "gitlab"}), encoding="utf-8")
    cfg = load_config(path=p, load_env_file=False)
    assert cfg.theme == "olive"
    assert cfg.last_input_mode == "gitlab"


def test_ui_prefs_invalid_values_fall_back(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"theme": "pink", "last_input_mode": 5}), encoding="utf-8")
    cfg = load_config(path=p, load_env_file=False)
    assert cfg.theme == "blue"
    assert cfg.last_input_mode == "manual"


@pytest.mark.parametrize("old", ["light", "dark", "system"])
def test_legacy_themes_become_blue(tmp_path, old):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"theme": old}), encoding="utf-8")
    assert load_config(path=p, load_env_file=False).theme == "blue"


def test_update_settings_patches_only_given_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("JIRA_PASSWORD", "secret-from-env")
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"bot_token": "t"}), encoding="utf-8")
    update_settings({"theme": "dark"}, path=p)
    assert json.loads(p.read_text(encoding="utf-8")) == {"bot_token": "t", "theme": "dark"}


def test_update_settings_creates_file(tmp_path):
    p = tmp_path / "sub" / "settings.json"
    update_settings({"theme": "light"}, path=p)
    assert json.loads(p.read_text(encoding="utf-8")) == {"theme": "light"}


def test_update_settings_overwrites_corrupt_file(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text("{oops", encoding="utf-8")
    update_settings({"theme": "light"}, path=p)
    assert json.loads(p.read_text(encoding="utf-8")) == {"theme": "light"}


def test_update_settings_leaves_no_tmp_file(tmp_path):
    p = tmp_path / "settings.json"
    update_settings({"theme": "dark"}, path=p)
    assert [f.name for f in tmp_path.iterdir()] == ["settings.json"]


def test_ticket_columns_default_empty(tmp_path):
    cfg = load_config(path=tmp_path / "missing.json", load_env_file=False)
    assert cfg.ticket_columns == {}


def test_ticket_columns_from_json_normalized(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"ticket_columns": {"key": 1, "task": 2, "flow": 1, "why": 0}}), encoding="utf-8")
    assert load_config(path=p, load_env_file=False).ticket_columns == {}  # ноль недопустим
    p.write_text(json.dumps({"ticket_columns": {"key": 1, "task": 2, "flow": 1, "why": 1}}), encoding="utf-8")
    assert load_config(path=p, load_env_file=False).ticket_columns == {
        "key": 0.2, "task": 0.4, "flow": 0.2, "why": 0.2}


def test_ticket_columns_invalid_ignored(tmp_path):
    p = tmp_path / "settings.json"
    for bad in ("x", [1, 2], {"key": 1}, {"key": "a", "task": 1, "flow": 1, "why": 1}):
        p.write_text(json.dumps({"ticket_columns": bad}), encoding="utf-8")
        assert load_config(path=p, load_env_file=False).ticket_columns == {}


def test_rules_and_field_cache_defaults(tmp_path):
    from core import rules
    cfg = load_config(path=tmp_path / "missing.json", load_env_file=False)
    assert cfg.rules == rules.default_ruleset()
    assert cfg.jira_fields == {}


def test_rules_from_json_and_garbage(tmp_path):
    from core import rules
    custom = {"version": 1, "rules": [], "default": None, "qa_statuses": []}
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"rules": custom, "jira_fields": {"fields": [], "projects": ["DEV"]}}), encoding="utf-8")
    cfg = load_config(path=p, load_env_file=False)
    assert cfg.rules == custom
    assert cfg.jira_fields == {"fields": [], "projects": ["DEV"]}
    p.write_text(json.dumps({"rules": {"rules": "x"}, "jira_fields": "x"}), encoding="utf-8")
    cfg = load_config(path=p, load_env_file=False)
    assert cfg.rules == rules.default_ruleset()
    assert cfg.jira_fields == {}
