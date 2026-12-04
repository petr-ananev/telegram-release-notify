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
    assert api.fetch_from_gitlab("1.0.0-rc1") == {"error": "busy"}
    assert api.resend_telegram() == {"error": "busy"}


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
    assert res["browse_url"] == "https://jira.x/browse/"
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


def _no_call(*args, **kwargs):
    raise AssertionError("must not be called")


def test_execute_rule_target_and_assign(api, monkeypatch, sent):
    api._issues = {"T-1": _issue("T-1")}
    api._targets = {"T-1": ("Testing", None)}
    targets = []
    monkeypatch.setattr(api_mod.jira_client, "transition_to",
                        lambda j, i, m, t, log=None: (targets.append(t), TransitionResult(True, 2))[1])
    monkeypatch.setattr(api_mod.jira_client, "assign_qa",
                        lambda i, testers, lead, log=None: AssignResult(True, "lead"))

    res = api.execute(["T-1"], "QA", "26.1.0", "7")

    assert targets == ["Testing"]
    assert res["results"] == [{"key": "T-1", "ok": True, "skipped": False, "steps": 2,
                               "assignee": "lead", "detail": ""}]
    assert res["telegram_ok"] is True
    assert "T-1" in res["message"] and sent == [res["message"]]


def test_execute_override_none_skips_status_and_assignee(api, monkeypatch):
    api._issues = {"T-1": _issue("T-1")}
    api._targets = {"T-1": ("Testing", None)}
    monkeypatch.setattr(api_mod.jira_client, "transition_to", _no_call)
    monkeypatch.setattr(api_mod.jira_client, "assign_qa", _no_call)
    res = api.execute(["T-1"], "QA", "1", "1", {"T-1": None})
    assert res["results"][0]["skipped"] is True
    assert res["results"][0]["ok"] is True


def test_execute_auto_skip_without_override(api, monkeypatch):
    api._issues = {"T-1": _issue("T-1", status="Testing")}
    api._targets = {"T-1": ("Testing", "already")}
    monkeypatch.setattr(api_mod.jira_client, "transition_to", _no_call)
    res = api.execute(["T-1"], "QA", "1", "1")
    assert res["results"][0]["skipped"] is True


def test_execute_override_non_qa_status_does_not_assign(api, monkeypatch):
    api._issues = {"T-1": _issue("T-1")}
    api._targets = {"T-1": ("Testing", None)}
    targets = []
    monkeypatch.setattr(api_mod.jira_client, "transition_to",
                        lambda j, i, m, t, log=None: (targets.append(t), TransitionResult(True, 1))[1])
    monkeypatch.setattr(api_mod.jira_client, "assign_qa", _no_call)
    res = api.execute(["T-1"], "QA", "1", "1", {"T-1": "Review"})
    assert targets == ["Review"]
    assert res["results"][0]["assignee"] is None


def test_execute_assign_failure_marks_result(api, monkeypatch):
    api._issues = {"T-1": _issue("T-1")}
    api._targets = {"T-1": ("Testing", None)}
    monkeypatch.setattr(api_mod.jira_client, "transition_to",
                        lambda *a, **k: TransitionResult(True, 1))
    monkeypatch.setattr(api_mod.jira_client, "assign_qa",
                        lambda *a, **k: AssignResult(False, None, "не задан QA-лид"))
    r = api.execute(["T-1"], "QA", "1", "1")["results"][0]
    assert r["ok"] is False and r["detail"] == "не задан QA-лид"


def test_execute_reports_progress(api, monkeypatch):
    api._issues = {"T-1": _issue("T-1")}
    api._targets = {"T-1": ("Testing", "already")}
    api._window = MagicMock()
    api.execute(["T-1"], "QA", "1", "1")
    calls = [c.args[0] for c in api._window.evaluate_js.call_args_list]
    assert 'ticketProgress("T-1", "running")' in calls
    assert any(c.startswith('ticketProgress("T-1", "done", {') for c in calls)
    assert 'telegramProgress("sending")' in calls


def test_retry_none_target_is_noop(api, monkeypatch):
    monkeypatch.setattr(api_mod.jira_client, "transition_to", _no_call)
    assert api.retry_ticket("T-1", None)["skipped"] is True


def test_retry_reloads_issue(api, monkeypatch):
    fresh = _issue("T-1", status="Review")
    api._jira.issue.return_value = fresh
    seen = []
    monkeypatch.setattr(api_mod.jira_client, "transition_to",
                        lambda j, i, m, t, log=None: (seen.append(i), TransitionResult(True, 1))[1])
    monkeypatch.setattr(api_mod.jira_client, "assign_qa",
                        lambda *a, **k: AssignResult(True, "lead"))
    res = api.retry_ticket("T-1", "Testing")
    assert seen == [fresh] and api._issues["T-1"] is fresh
    assert res["ok"] is True and res["assignee"] == "lead"


def test_resend_returns_message(api, sent):
    api._last_message = "hello"
    assert api.resend_telegram() == {"ok": True, "error": "", "message": "hello"}


def test_js_failure_does_not_abort_execute(api, sent):
    api._issues = {"T-1": _issue("T-1"), "T-2": _issue("T-2")}
    api._targets = {"T-1": ("Testing", "already"), "T-2": ("Testing", "already")}
    api._window = MagicMock()
    api._window.evaluate_js.side_effect = Exception("boom")
    res = api.execute(["T-1", "T-2"], "QA", "1", "1")
    assert [r["key"] for r in res["results"]] == ["T-1", "T-2"]
    assert res["telegram_ok"] is True
    assert sent == [res["message"]]


def test_set_ui_prefs_non_dict_ignored(api, monkeypatch):
    patches = []
    monkeypatch.setattr(api_mod, "update_settings", patches.append)
    assert api.set_ui_prefs(None) == {"ok": True}
    assert api.set_ui_prefs("dark") == {"ok": True}
    assert patches == []


def test_busy_released_after_exception(api, monkeypatch):
    api._issues = {"T-1": _issue("T-1")}
    api._targets = {"T-1": ("Testing", None)}

    def boom(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(api_mod.jira_client, "transition_to", boom)
    with pytest.raises(RuntimeError):
        api.execute(["T-1"], "QA", "1", "1")
    assert api._busy is False
    assert api.resend_telegram().get("error") != "busy"


def test_explicit_override_on_auto_skipped_ticket_transitions(api, monkeypatch):
    api._issues = {"T-1": _issue("T-1", status="Testing")}
    api._targets = {"T-1": ("Testing", "already")}
    targets = []
    monkeypatch.setattr(api_mod.jira_client, "transition_to",
                        lambda j, i, m, t, log=None: (targets.append(t), TransitionResult(True, 1))[1])
    api.execute(["T-1"], "QA", "1", "1", {"T-1": "Review"})
    assert targets == ["Review"]


def test_set_window_theme_paints_titlebar(api, monkeypatch):
    calls = []
    monkeypatch.setattr(api_mod, "apply_titlebar", lambda hwnd, dark: (calls.append((hwnd, dark)), True)[1])
    api._hwnd = 42
    assert api.set_window_theme("dark") == {"ok": True}
    assert api.set_window_theme("light") == {"ok": True}
    assert calls == [(42, True), (42, False)]


def test_set_window_theme_rejects_unknown(api, monkeypatch):
    calls = []
    monkeypatch.setattr(api_mod, "apply_titlebar", lambda hwnd, dark: calls.append(1))
    assert api.set_window_theme("system") == {"ok": False}
    assert api.set_window_theme(None) == {"ok": False}
    assert calls == []


def test_set_ui_prefs_ticket_columns(api, monkeypatch):
    patches = []
    monkeypatch.setattr(api_mod, "update_settings", patches.append)
    api.set_ui_prefs({"ticket_columns": {"key": 1, "task": 1, "flow": 1, "why": 1}})
    api.set_ui_prefs({"ticket_columns": {"key": 1}})
    assert patches == [{"ticket_columns": {"key": 0.25, "task": 0.25, "flow": 0.25, "why": 0.25}}]
