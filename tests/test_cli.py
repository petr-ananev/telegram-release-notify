import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import release_notify
from core import rules


def _issue(key, type_name, parent=None):
    issue = MagicMock()
    issue.key = key
    issue.fields.summary = "Fix"
    issue.fields.issuetype.name = type_name
    fields = {"issuetype": {"name": type_name, "subtask": type_name == "Sub-task"}, "components": []}
    if parent:
        fields["parent"] = {"key": parent}
    issue.raw = {"key": key, "fields": fields}
    return issue


def _run(monkeypatch, ruleset, issues, siblings_calls, assigned=None, failing=()):
    cfg = SimpleNamespace(is_valid=lambda: True, gitlab_ready=lambda: False, jira_host="jira.x",
                          qa_testers=[], qa_lead="lead", rules=ruleset)
    changed = []
    assigned = [] if assigned is None else assigned
    monkeypatch.setattr(release_notify, "load_config", lambda: cfg)
    monkeypatch.setattr(release_notify.jira_client, "connect", lambda c: MagicMock())
    monkeypatch.setattr(release_notify.jira_client, "find_issues", lambda jira, tickets: (issues, {}))
    monkeypatch.setattr(release_notify.jira_client, "load_workflow_matrix", lambda: {})
    monkeypatch.setattr(release_notify.jira_client, "load_siblings",
                        lambda jira, raws, log=None: siblings_calls.append(len(raws)) or {})
    monkeypatch.setattr(release_notify.jira_client, "change_issue_status",
                        lambda jira, issue, matrix, target:
                        changed.append((issue.key, target)) or issue.key not in failing)
    monkeypatch.setattr(release_notify.jira_client, "change_assignee",
                        lambda issue, *a, **k: assigned.append(issue.key) or True)
    monkeypatch.setattr(release_notify, "send_telegram", lambda c, m: (True, ""))
    monkeypatch.setattr(sys, "argv", ["release_notify.py", "QA", "26.1.0", "7",
                                      *[f"x({i.key} fix)" for i in issues]])
    release_notify.main()
    return changed


def test_cli_uses_configured_rules(monkeypatch):
    calls = []
    changed = _run(monkeypatch, rules.default_ruleset(),
                   [_issue("DEV-1", "Bug"), _issue("DEV-2", "Task"), _issue("DEV-3", "Sub-task", "DEV-9")], calls)
    assert changed == [("DEV-1", "DEV Ready For Testing"), ("DEV-2", "Testing"), ("DEV-3", "Closed")]
    assert calls == [3]          # соседи грузятся, правило BE/FE использует порядок сабтаски


def test_cli_skips_keep_and_does_not_load_siblings_when_unused(monkeypatch):
    ruleset = {"version": 1, "rules": [{"name": "keep bugs", "enabled": True, "target": None,
                                        "conditions": [{"field": "issuetype", "label": "Тип", "op": "in",
                                                        "values": ["Bug"]}]}],
               "default": "Testing", "qa_statuses": ["Testing"]}
    calls = []
    changed = _run(monkeypatch, ruleset, [_issue("DEV-1", "Bug"), _issue("DEV-2", "Task")], calls)
    assert changed == [("DEV-2", "Testing")]
    assert calls == []


def test_cli_assigns_only_after_move_into_qa_status(monkeypatch):
    assigned = []
    _run(monkeypatch, rules.default_ruleset(),
         [_issue("DEV-1", "Bug"), _issue("DEV-2", "Task"), _issue("DEV-3", "Sub-task", "DEV-9")],
         [], assigned)
    assert assigned == ["DEV-1", "DEV-2"]       # закрытая сабтаска остаётся у разработчика


def test_cli_assigns_subtask_moved_to_testing(monkeypatch):
    ruleset = {"version": 1, "rules": [{"name": "subtasks", "enabled": True, "target": "Testing",
                                        "conditions": [{"field": "issuetype", "label": "Тип", "op": "in",
                                                        "values": ["Sub-task"]}]}],
               "default": "Testing", "qa_statuses": ["Testing"]}
    assigned = []
    _run(monkeypatch, ruleset, [_issue("DEV-3", "Sub-task", "DEV-9")], [], assigned)
    assert assigned == ["DEV-3"]


def test_cli_does_not_assign_kept_or_failed(monkeypatch):
    ruleset = {"version": 1, "rules": [{"name": "keep bugs", "enabled": True, "target": None,
                                        "conditions": [{"field": "issuetype", "label": "Тип", "op": "in",
                                                        "values": ["Bug"]}]}],
               "default": "Testing", "qa_statuses": ["Testing"]}
    assigned = []
    _run(monkeypatch, ruleset, [_issue("DEV-1", "Bug"), _issue("DEV-2", "Task")], [], assigned,
         failing={"DEV-2"})
    assert assigned == []
