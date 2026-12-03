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


def test_parse_and_fetch_enriches_tickets(api, monkeypatch):
    issue = _issue("DEV-1")
    issue.fields.reporter.name = "t1"
    comp = MagicMock()
    comp.name = "Talys.SDE.BackEnd"
    issue.fields.components = [comp]
    monkeypatch.setattr(api_mod.jira_client, "connect", lambda cfg: MagicMock())
    monkeypatch.setattr(api_mod.jira_client, "find_issues",
                        lambda jira, tickets, log=None: ([issue], {}))

    res = api.parse_and_fetch("abc(DEV-1 fix)\n\n")

    t = res["tickets"][0]
    assert t["target"] == "Testing"
    assert t["rule"] == "по умолчанию"
    assert t["skip_reason"] is None
    assert t["assignee"] == "t1"
    assert t["components"] == ["Talys.SDE.BackEnd"]
    assert [s["status"] for s in t["statuses"]][:2] == ["Blocked", "Review"]
    assert res["commit_count"] == 1
    assert res["qa_statuses"] == ["Testing", "DEV Ready For Testing"]
    assert api._targets["DEV-1"] == ("Testing", None)


def test_parse_and_fetch_unknown_type_is_auto_skipped(api, monkeypatch):
    issue = _issue("DEV-2", type_name="Bug", status="DEV Ready For Testing")
    issue.fields.components = []
    monkeypatch.setattr(api_mod.jira_client, "connect", lambda cfg: MagicMock())
    monkeypatch.setattr(api_mod.jira_client, "find_issues",
                        lambda jira, tickets, log=None: ([issue], {}))
    res = api.parse_and_fetch("x(DEV-2)")
    t = res["tickets"][0]
    assert t["skip_reason"] == "unknown_type"   # Bug нет в тестовой матрице WF
    assert t["target"] == "DEV Ready For Testing"
