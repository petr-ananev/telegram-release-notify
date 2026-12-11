import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import app.api as api_mod
from app.api import Api
from core import rules, updater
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


def _issue(key, type_name="Task", status="In Progress", summary="Fix", components=(), parent=None,
           created="2026-11-01T10:00:00.000+0300"):
    issue = MagicMock()
    issue.key = key
    issue.fields.issuetype.name = type_name
    issue.fields.status.name = status
    issue.fields.summary = summary
    fields = {"issuetype": {"name": type_name, "subtask": type_name == "Sub-task"},
              "status": {"name": status}, "summary": summary, "created": created,
              "components": [{"name": c} for c in components]}
    if parent:
        fields["parent"] = {"key": parent}
    issue.raw = {"key": key, "fields": fields}
    return issue


@pytest.fixture
def cfg():
    return SimpleNamespace(
        qa_testers=["t1"], qa_lead="lead", jira_host="jira.x", bot_token="b",
        chat_id="c", telegram_proxy="", is_valid=lambda: True, gitlab_ready=lambda: True,
        rules=rules.default_ruleset(), jira_fields={"fields": [], "projects": ["DEV", "T"]})


@pytest.fixture
def sent():
    return []


@pytest.fixture
def api(monkeypatch, cfg, sent):
    monkeypatch.setattr(api_mod, "load_config", lambda: cfg)
    monkeypatch.setattr(api_mod.jira_client, "load_workflow_matrix", lambda log=None: WF)
    monkeypatch.setattr(api_mod, "send_telegram",
                        lambda c, message: (sent.append(message), (True, ""))[1])
    # никогда не трогаем настоящий settings.json и JIRA
    monkeypatch.setattr(api_mod, "update_settings", lambda patch: None)
    monkeypatch.setattr(api_mod.jira_client, "field_catalog", lambda jira, projects, log=None: [])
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


def test_get_rules_shape(api, cfg):
    r = api.get_rules()
    assert r["ruleset"] == cfg.rules
    assert r["defaults"] == rules.default_ruleset()
    assert "Testing" in r["statuses"] and "Closed" in r["statuses"]
    assert [f["id"] for f in r["catalog"]][:2] == ["issuetype", "components"]
    assert r["has_search"] is False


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


def test_parse_and_fetch_predicts_qa_assignee_for_subtask(api, monkeypatch):
    issue = _issue("DEV-3", type_name="Sub-task", status="Open", parent="DEV-9")
    issue.fields.reporter.name = "dev"
    issue.fields.components = []
    monkeypatch.setattr(api_mod.jira_client, "connect", lambda cfg: MagicMock())
    monkeypatch.setattr(api_mod.jira_client, "find_issues",
                        lambda jira, tickets, log=None: ([issue], {}))
    monkeypatch.setattr(api_mod.jira_client, "load_siblings", lambda jira, raws, log=None: {})
    t = api.parse_and_fetch("x(DEV-3)")["tickets"][0]
    assert t["assignee"] == "lead"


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
    api._issues = {"T-1": _issue("T-1", status="Open")}
    api._targets = {"T-1": ("Testing", "no_path")}
    monkeypatch.setattr(api_mod.jira_client, "transition_to", _no_call)
    monkeypatch.setattr(api_mod.jira_client, "assign_qa", _no_call)
    res = api.execute(["T-1"], "QA", "1", "1")
    assert res["results"][0]["skipped"] is True


def test_execute_rule_keep_skips_status_and_assignee(api, monkeypatch):
    api._issues = {"T-1": _issue("T-1", status="Testing")}
    api._targets = {"T-1": (None, "rule_keep")}
    monkeypatch.setattr(api_mod.jira_client, "transition_to", _no_call)
    monkeypatch.setattr(api_mod.jira_client, "assign_qa", _no_call)
    res = api.execute(["T-1"], "QA", "1", "1")
    assert res["results"][0]["skipped"] is True


def _record_assign(assigned, who="t1"):
    return lambda issue, testers, lead, log=None: (assigned.append(issue.key), AssignResult(True, who))[1]


def test_execute_already_in_qa_status_still_assigns(api, monkeypatch):
    # тикет уже в целевом QA-статусе: переходов нет, но исполнитель меняется на QA
    api._issues = {"T-1": _issue("T-1", status="Testing")}
    api._targets = {"T-1": ("Testing", "already")}
    assigned = []
    monkeypatch.setattr(api_mod.jira_client, "assign_qa", _record_assign(assigned))
    r = api.execute(["T-1"], "QA", "1", "1")["results"][0]
    assert assigned == ["T-1"]
    assert r == {"key": "T-1", "ok": True, "skipped": False, "steps": 0,
                 "assignee": "t1", "detail": ""}


def test_execute_already_in_non_qa_status_keeps_assignee(api, monkeypatch):
    api._issues = {"T-1": _issue("T-1", status="Closed")}
    api._targets = {"T-1": ("Closed", "already")}
    monkeypatch.setattr(api_mod.jira_client, "assign_qa", _no_call)
    r = api.execute(["T-1"], "QA", "1", "1")["results"][0]
    assert r["ok"] is True and r["steps"] == 0 and r["assignee"] is None


def test_execute_subtask_moved_to_qa_status_assigns(api, monkeypatch):
    api._issues = {"T-1": _issue("T-1", type_name="Sub-task")}
    api._targets = {"T-1": ("Testing", None)}
    monkeypatch.setattr(api_mod.jira_client, "transition_to",
                        lambda *a, **k: TransitionResult(True, 2))
    assigned = []
    monkeypatch.setattr(api_mod.jira_client, "assign_qa", _record_assign(assigned, "lead"))
    r = api.execute(["T-1"], "QA", "1", "1")["results"][0]
    assert assigned == ["T-1"] and r["assignee"] == "lead"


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
    api._targets = {"T-1": (None, "rule_keep")}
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
    api._targets = {"T-1": (None, "rule_keep"), "T-2": (None, "rule_keep")}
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


# ── конструктор правил ──

WF_SUB = {**WF, "Sub-task": {"Open": {"In Progress": "s"}, "In Progress": {"Testing": "t", "Closed": "c"},
                             "Testing": {"Closed": "c"}, "Closed": {}},
          "Bug": {"Open": {"DEV Ready For Testing": "d"}, "DEV Ready For Testing": {}}}
BE = "Talys.SDE.BackEnd"
T1, T2 = "2026-11-01T10:00:00.000+0300", "2026-11-02T10:00:00.000+0300"


def _two_be(monkeypatch, api, calls=None):
    a = _issue("DEV-10", "Sub-task", "In Progress", "BE - a", components=[BE], parent="DEV-1", created=T1)
    b = _issue("DEV-11", "Sub-task", "In Progress", "BE - b", components=[BE], parent="DEV-1", created=T2)
    monkeypatch.setattr(api_mod.jira_client, "load_workflow_matrix", lambda log=None: WF_SUB)
    monkeypatch.setattr(api_mod.jira_client, "connect", lambda cfg: MagicMock())
    monkeypatch.setattr(api_mod.jira_client, "find_issues", lambda jira, tickets, log=None: ([a, b], {}))
    sibs = [{"key": "DEV-10", "created": T1, "summary": "BE - a"}, {"key": "DEV-11", "created": T2, "summary": "BE - b"}]

    def load(jira, raws, log=None):
        if calls is not None:
            calls.append([r["key"] for r in raws])
        return {"DEV-1": sibs}

    monkeypatch.setattr(api_mod.jira_client, "load_siblings", load)


def test_fetch_applies_be_fe_rule(api, monkeypatch):
    _two_be(monkeypatch, api)
    res = api.parse_and_fetch("x(DEV-10)\ny(DEV-11)")
    by = {t["key"]: t for t in res["tickets"]}
    assert (by["DEV-10"]["target"], by["DEV-10"]["rule"]) == ("Closed", "Сабтаски")
    assert (by["DEV-11"]["target"], by["DEV-11"]["rule"]) == ("Testing", "Лишние BE/FE-сабтаски")
    assert api.get_rules()["has_search"] is True


def test_fetch_rule_keep(api, monkeypatch, cfg):
    cfg.rules = {"version": 1, "rules": [{"name": "keep", "enabled": True, "conditions": [], "target": None}],
                 "default": "Testing", "qa_statuses": ["Testing"]}
    issue = _issue("DEV-1")
    monkeypatch.setattr(api_mod.jira_client, "connect", lambda c: MagicMock())
    monkeypatch.setattr(api_mod.jira_client, "find_issues", lambda jira, tickets, log=None: ([issue], {}))
    t = api.parse_and_fetch("x(DEV-1)")["tickets"][0]
    assert (t["target"], t["rule"], t["skip_reason"]) == (None, "keep", "rule_keep")
    assert api._targets["DEV-1"] == (None, "rule_keep")
    assert api.parse_and_fetch.__self__ is api  # sanity


def test_fetch_refreshes_field_cache_when_projects_missing(api, monkeypatch, cfg):
    cfg.jira_fields = {}
    patches, calls = [], []
    monkeypatch.setattr(api_mod, "update_settings", patches.append)
    monkeypatch.setattr(api_mod.jira_client, "field_catalog",
                        lambda jira, projects, log=None: calls.append(projects) or [{"id": "cf"}])
    monkeypatch.setattr(api_mod.jira_client, "connect", lambda c: MagicMock())
    monkeypatch.setattr(api_mod.jira_client, "find_issues", lambda jira, tickets, log=None: ([_issue("DEV-1")], {}))
    api.parse_and_fetch("x(DEV-1)")
    assert calls == [["DEV"]]
    assert patches[0]["jira_fields"]["projects"] == ["DEV"]
    assert patches[0]["jira_fields"]["fields"] == [{"id": "cf"}]


def test_save_rules_validates_and_retargets(api, monkeypatch, cfg):
    _two_be(monkeypatch, api)
    api.parse_and_fetch("x(DEV-10)\ny(DEV-11)")
    patches = []
    monkeypatch.setattr(api_mod, "update_settings", patches.append)
    bad = rules.default_ruleset()
    bad["default"] = "Nope"
    res = api.save_rules(bad)
    assert res["ok"] is False and res["errors"] and patches == []
    off = rules.default_ruleset()
    for r in off["rules"]:
        if r["name"] == "Лишние BE/FE-сабтаски":
            r["enabled"] = False
    res = api.save_rules(off)
    assert res["ok"] is True and patches == [{"rules": off}]
    assert {t["key"]: t["target"] for t in res["tickets"]} == {"DEV-10": "Closed", "DEV-11": "Closed"}
    assert api._targets["DEV-11"] == ("Closed", None)


def test_save_rules_without_search(api, monkeypatch):
    monkeypatch.setattr(api_mod.jira_client, "load_workflow_matrix", lambda log=None: WF_SUB)
    assert api.save_rules(rules.default_ruleset()) == {"ok": True, "tickets": []}


def test_preview_rules_rows_and_sibling_cache(api, monkeypatch):
    calls = []
    _two_be(monkeypatch, api, calls)
    api.parse_and_fetch("x(DEV-10)\ny(DEV-11)")
    first = api.preview_rules(rules.default_ruleset())
    api.preview_rules(rules.default_ruleset())
    assert len(calls) == 1
    by = {r["key"]: r for r in first["rows"]}
    assert by["DEV-11"]["order"] == "2 из 2" and by["DEV-11"]["target"] == "Testing"
    assert by["DEV-10"]["components"] == [BE] and by["DEV-10"]["type"] == "Sub-task"
    bad = rules.default_ruleset()
    bad["rules"][0]["conditions"][0]["values"] = []
    assert api.preview_rules(bad)["errors"]


def test_preview_rules_without_search(api, monkeypatch):
    monkeypatch.setattr(api_mod.jira_client, "load_workflow_matrix", lambda log=None: WF_SUB)
    assert api.preview_rules(rules.default_ruleset()) == {"rows": []}


def test_refresh_jira_fields(api, monkeypatch):
    assert api.refresh_jira_fields() == {"error": "no_search"}
    patches = []
    monkeypatch.setattr(api_mod, "update_settings", patches.append)
    monkeypatch.setattr(api_mod.jira_client, "field_catalog",
                        lambda jira, projects, log=None: [{"id": "cf_1", "name": "Epic Status", "kind": "list",
                                                           "multi": False, "values": ["Open"], "group": "project"}])
    monkeypatch.setattr(api_mod.jira_client, "connect", lambda c: MagicMock())
    monkeypatch.setattr(api_mod.jira_client, "find_issues", lambda jira, tickets, log=None: ([_issue("DEV-1")], {}))
    api.parse_and_fetch("x(DEV-1)")
    res = api.refresh_jira_fields()
    assert res["ok"] is True and res["fields_fetched_at"]
    assert res["catalog"][-1]["id"] == "cf_1"
    assert patches[-1]["jira_fields"]["projects"] == ["DEV"]


class _Win:
    def __init__(self, result):
        self.result, self.calls = result, []

    def create_file_dialog(self, kind, **kw):
        self.calls.append((kind, kw))
        return self.result


def test_export_and_import_round_trip(api, tmp_path, monkeypatch):
    monkeypatch.setattr(api_mod.jira_client, "load_workflow_matrix", lambda log=None: WF_SUB)
    path = tmp_path / "rules.json"
    api._window = _Win(str(path))
    rs = rules.default_ruleset()
    assert api.export_rules(rs) == {"ok": True, "path": str(path)}
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["app"] == "release-notify" and saved["rules"] == rs["rules"]
    assert api._window.calls[0][1]["save_filename"] == "release-notify-rules.json"
    api._window = _Win((str(path),))
    assert api.import_rules() == {"ruleset": rs}


def test_export_import_cancel_and_invalid(api, tmp_path):
    api._window = _Win(None)
    assert api.export_rules(rules.default_ruleset()) == {"ok": False, "cancelled": True}
    assert api.import_rules() == {"cancelled": True}
    bad = tmp_path / "bad.json"
    bad.write_text("{nope", encoding="utf-8")
    api._window = _Win(str(bad))
    assert "error" in api.import_rules()
    bad.write_text(json.dumps({"version": 1, "rules": "x"}), encoding="utf-8")
    assert "error" in api.import_rules()


def test_execute_assigns_only_for_configured_qa_statuses(api, monkeypatch, cfg):
    cfg.rules = {**rules.default_ruleset(), "qa_statuses": ["Review"]}
    api._issues = {"T-1": _issue("T-1")}
    api._targets = {"T-1": ("Testing", None)}
    monkeypatch.setattr(api_mod.jira_client, "transition_to",
                        lambda *a, **k: TransitionResult(True, 2, ""))
    assigned = []
    monkeypatch.setattr(api_mod.jira_client, "assign_qa",
                        lambda *a, **k: assigned.append(1) or AssignResult(True, "t1", ""))
    api.execute(["T-1"], "QA", "1", "1")
    assert assigned == []


# ── обновление приложения ──

REL = updater.Release("v2.0.0", "https://github.com/r/releases/tag/v2.0.0",
                      [{"name": "ReleaseNotify-windows.exe", "url": "https://x/w.exe", "size": 3}])


def _updater(monkeypatch, current="v1.0.0", release=REL, target=(Path("C:/apps/R.exe"), None), asset=True):
    monkeypatch.setattr(api_mod, "VERSION", current)
    if isinstance(release, Exception):
        def boom(*a, **k):
            raise release
        monkeypatch.setattr(api_mod.updater, "latest_release", boom)
    else:
        monkeypatch.setattr(api_mod.updater, "latest_release", lambda *a, **k: release)
    monkeypatch.setattr(api_mod.updater, "install_target", lambda *a, **k: target)
    monkeypatch.setattr(api_mod.updater, "pick_asset", lambda assets, *a: assets[0] if asset else None)


def test_get_settings_reports_app_version(api, monkeypatch, cfg):
    monkeypatch.setattr(api_mod, "VERSION", "v1.4.0")
    assert api.get_settings()["app_version"] == "v1.4.0"


def test_check_update_newer(api, monkeypatch):
    _updater(monkeypatch)
    assert api.check_update() == {"current": "v1.0.0", "latest": "v2.0.0", "newer": True, "dev": False,
                                  "url": REL.url, "can_install": True, "reason": None}


def test_check_update_same_version_and_dev(api, monkeypatch):
    _updater(monkeypatch, current="v2.0.0")
    assert api.check_update()["newer"] is False
    _updater(monkeypatch, current="dev")
    r = api.check_update()
    assert r["newer"] is False and r["dev"] is True


@pytest.mark.parametrize("target, asset, reason", [
    ((None, "source"), True, "source"),
    ((None, "translocated"), True, "translocated"),
    ((Path("C:/R.exe"), None), False, "no_asset"),
])
def test_check_update_cannot_install(api, monkeypatch, target, asset, reason):
    _updater(monkeypatch, target=target, asset=asset)
    r = api.check_update()
    assert r["can_install"] is False and r["reason"] == reason


def test_check_update_network_error(api, monkeypatch):
    _updater(monkeypatch, release=RuntimeError("403 rate limit exceeded"))
    assert api.check_update() == {"current": "v1.0.0", "error": "403 rate limit exceeded"}


class _ClosingWin:
    def __init__(self):
        self.js, self.destroyed = [], False

    def evaluate_js(self, code):
        self.js.append(code)

    def destroy(self):
        self.destroyed = True


def test_install_update_installs_restarts_and_closes(api, monkeypatch):
    _updater(monkeypatch)
    api.check_update()
    calls = []

    def install(release, progress):
        progress(40)
        calls.append(("install", release.tag))
        return Path("C:/apps/R.exe")

    monkeypatch.setattr(api_mod.updater, "install", install)
    monkeypatch.setattr(api_mod.updater, "restart", lambda target: calls.append(("restart", target)))
    monkeypatch.setattr(api, "_close_soon", lambda: calls.append(("close",)))
    api._window = _ClosingWin()
    assert api.install_update() == {"ok": True}
    assert calls == [("install", "v2.0.0"), ("restart", Path("C:/apps/R.exe")), ("close",)]
    assert api._window.js == ["updateProgress(40)"]


def test_install_update_fetches_release_when_not_checked(api, monkeypatch):
    _updater(monkeypatch)
    seen = []
    monkeypatch.setattr(api_mod.updater, "install", lambda release, progress: seen.append(release) or Path("x"))
    monkeypatch.setattr(api_mod.updater, "restart", lambda target: None)
    monkeypatch.setattr(api, "_close_soon", lambda: None)
    assert api.install_update() == {"ok": True} and seen == [REL]


def test_install_update_reports_update_error(api, monkeypatch):
    _updater(monkeypatch)

    def install(release, progress):
        raise updater.UpdateError("readonly")

    monkeypatch.setattr(api_mod.updater, "install", install)
    restarted = []
    monkeypatch.setattr(api_mod.updater, "restart", restarted.append)
    assert api.install_update() == {"ok": False, "reason": "readonly", "error": "readonly", "url": REL.url}
    assert restarted == []


def test_install_update_reports_other_errors(api, monkeypatch):
    _updater(monkeypatch)

    def install(release, progress):
        raise OSError("disk full")

    monkeypatch.setattr(api_mod.updater, "install", install)
    r = api.install_update()
    assert r["ok"] is False and "disk full" in r["error"] and r["url"] == REL.url


def test_install_update_without_network(api, monkeypatch):
    _updater(monkeypatch, release=RuntimeError("offline"))
    r = api.install_update()
    assert r == {"ok": False, "error": "offline", "url": updater.RELEASES_PAGE}


def test_install_update_is_guarded(api, monkeypatch):
    _updater(monkeypatch)
    api._busy = True
    assert api.install_update() == {"error": "busy"}


def test_close_soon_destroys_window(api, monkeypatch):
    started = []

    class _Timer:
        def __init__(self, delay, fn):
            started.append(delay)
            self.fn = fn

        def start(self):
            self.fn()

    monkeypatch.setattr(api_mod.threading, "Timer", _Timer)
    api._window = _ClosingWin()
    api._close_soon()
    assert api._window.destroyed and started and started[0] > 0
