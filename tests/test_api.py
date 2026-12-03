from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import app.api as api_mod
from app.api import Api
from core.jira_client import AssignResult, TransitionResult

WF = {
    "Task": {
        "Open": {"In Progress": "Start"},
        "In Progress": {"Review": "To Review", "Blocked": "Block"},
        "Review": {"Testing": "To Test", "In Progress": "Back"},
        "Testing": {"Closed": "Close"},
        "Blocked": {},
        "Closed": {},
    }
}


def _issue(key, type_name="Task", status="In Progress", summary="Fix"):
    issue = MagicMock()
    issue.key = key
    issue.fields.issuetype.name = type_name
    issue.fields.status.name = status
    issue.fields.summary = summary
    return issue


@pytest.fixture
def cfg():
    return SimpleNamespace(
        qa_testers=["t1"], qa_lead="lead", jira_host="jira.x", bot_token="b",
        chat_id="c", telegram_proxy="", is_valid=lambda: True, gitlab_ready=lambda: True)


@pytest.fixture
def sent():
    return []


@pytest.fixture
def api(monkeypatch, cfg, sent):
    monkeypatch.setattr(api_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(api_mod.jira_client, "load_workflow_matrix", lambda log=None: WF)
    monkeypatch.setattr(api_mod, "send_telegram",
                        lambda c, message: (sent.append(message), (True, ""))[1])
    a = Api()
    a._jira = MagicMock()
    return a


def test_save_settings_writes_only_connection_and_team_fields(api, monkeypatch):
    patches = []
    monkeypatch.setattr(api_mod, "update_settings", patches.append)
    res = api.save_settings({"bot_token": "x", "theme": "dark", "qa_testers": ["a"]})
    assert set(patches[0]) == set(api_mod.SETTINGS_FIELDS)
    assert "theme" not in patches[0]
    assert patches[0]["qa_testers"] == ["a"]
    assert res == {"valid": False}


def test_set_ui_prefs_filters_keys_and_values(api, monkeypatch):
    patches = []
    monkeypatch.setattr(api_mod, "update_settings", patches.append)
    api.set_ui_prefs({"theme": "dark", "last_input_mode": "bogus", "bot_token": "x"})
    assert patches == [{"theme": "dark"}]


def test_set_ui_prefs_ignores_empty_patch(api, monkeypatch):
    patches = []
    monkeypatch.setattr(api_mod, "update_settings", patches.append)
    api.set_ui_prefs({"theme": "pink"})
    assert patches == []


def test_get_rules(api):
    assert api.get_rules()["default"] == "Testing"


def test_busy_guard(api):
    api._busy = True
    assert api.execute(["T-1"], "QA", "1", "1") == {"error": "busy"}
    assert api.parse_and_fetch("x") == {"error": "busy"}
    assert api.retry_ticket("T-1", "Testing") == {"error": "busy"}
