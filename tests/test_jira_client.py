from unittest.mock import MagicMock

from core.jira_client import (
    QA_STATUSES,
    AssignResult,
    TransitionResult,
    assign_qa,
    change_assignee,
    default_rules,
    find_path_to_target,
    load_workflow_matrix,
    pick_assignee,
    resolve_target,
    should_assign,
    skip_reason,
    statuses_for,
    target_status_for,
    transition_to,
)

MATRIX = {
    "Bug": {
        "Open": {"In Progress": "Start Progress"},
        "In Progress": {"DEV Ready For Testing": "Ready", "Open": "Stop"},
        "DEV Ready For Testing": {},
    }
}


def test_bfs_finds_shortest_path():
    path = find_path_to_target(MATRIX, "Bug", "Open", "DEV Ready For Testing")
    assert path == ["Open", "In Progress", "DEV Ready For Testing"]


def test_bfs_same_status():
    assert find_path_to_target(MATRIX, "Bug", "Open", "Open") == ["Open"]


def test_bfs_no_path():
    assert find_path_to_target(MATRIX, "Bug", "DEV Ready For Testing", "Open") == []


def test_bfs_unknown_issue_type():
    assert find_path_to_target(MATRIX, "Epic", "Open", "Testing") == []


def _issue_with_reporter(name):
    issue = MagicMock()
    issue.fields.reporter.name = name
    return issue


def test_pick_assignee_reporter_is_tester():
    issue = _issue_with_reporter("tester1")
    assert pick_assignee(issue, ["tester1", "tester2"], "lead") == "tester1"


def test_pick_assignee_reporter_not_tester():
    issue = _issue_with_reporter("someone")
    assert pick_assignee(issue, ["tester1"], "lead") == "lead"


def test_pick_assignee_no_reporter():
    issue = MagicMock()
    issue.fields.reporter = None
    assert pick_assignee(issue, ["tester1"], "lead") is None


def test_change_assignee_empty_lead_logs_config_warning():
    issue = _issue_with_reporter("someone")
    lines = []
    assert change_assignee(issue, ["t1"], "", log=lines.append) is False
    assert "QA lead not configured" in lines[0]
    issue.update.assert_not_called()


def test_subtask_closes_without_testing_or_reassignment():
    issue = _issue_with_reporter("tester1")
    issue.fields.issuetype.name = "Sub-task"
    target = target_status_for(issue)
    assert target == "Closed"
    matrix = load_workflow_matrix()
    for status in matrix["Sub-task"]:
        path = find_path_to_target(matrix, "Sub-task", status, target)
        assert path[-1] == "Closed"
        assert "Testing" not in path[1:]
    assert change_assignee(issue, ["tester1"], "lead")
    issue.update.assert_not_called()


def _issue_of_type(type_name):
    issue = MagicMock()
    issue.fields.issuetype.name = type_name
    return issue


def test_resolve_target_bug():
    assert resolve_target(_issue_of_type("Bug")) == ("DEV Ready For Testing", "Bug")


def test_resolve_target_subtask():
    assert resolve_target(_issue_of_type("Sub-task")) == ("Closed", "Sub-task")


def test_resolve_target_default():
    assert resolve_target(_issue_of_type("Improvement")) == ("Testing", "по умолчанию")


def test_target_status_for_delegates_to_resolve_target():
    assert target_status_for(_issue_of_type("Bug")) == "DEV Ready For Testing"
    assert target_status_for(_issue_of_type("Task")) == "Testing"


def test_default_rules_shape():
    assert default_rules() == {
        "rules": [
            {"type": "Bug", "status": "DEV Ready For Testing"},
            {"type": "Sub-task", "status": "Closed"},
        ],
        "default": "Testing",
        "qa_statuses": ["Testing", "DEV Ready For Testing"],
    }


def test_should_assign():
    assert should_assign("Task", "Testing") is True
    assert should_assign("Bug", "DEV Ready For Testing") is True
    assert should_assign("Task", "Review") is False
    assert should_assign("Sub-task", "Testing") is False
    assert QA_STATUSES == ("Testing", "DEV Ready For Testing")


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


def test_statuses_for_orders_reachable_then_unreachable():
    result = statuses_for(WF, "Task", "In Progress")
    assert [s["status"] for s in result] == ["Blocked", "Review", "Testing", "Closed", "Open"]
    assert result[1] == {"status": "Review", "steps": 1, "path": ["In Progress", "Review"]}
    assert result[2]["path"] == ["In Progress", "Review", "Testing"]
    assert result[3]["steps"] == 3
    assert result[4] == {"status": "Open", "steps": None, "path": None}


def test_statuses_for_excludes_current():
    assert "In Progress" not in [s["status"] for s in statuses_for(WF, "Task", "In Progress")]


def test_statuses_for_unknown_type():
    assert statuses_for(WF, "Epic", "Open") == []


def test_statuses_for_unknown_current_marks_all_unreachable():
    result = statuses_for(WF, "Task", "Code Review")
    assert all(s["steps"] is None for s in result)
    assert len(result) == 6


def test_skip_reason_branches():
    assert skip_reason(WF, "Epic", "Open", "Testing") == "unknown_type"
    assert skip_reason(WF, "Task", "Testing", "Testing") == "already"
    assert skip_reason(WF, "Task", "Code Review", "Testing") == "unknown_status"
    assert skip_reason(WF, "Task", "Blocked", "Testing") == "no_path"
    assert skip_reason(WF, "Task", "In Progress", "Testing") is None


def _task_issue(status="In Progress", type_name="Task"):
    issue = MagicMock()
    issue.key = "T-1"
    issue.fields.issuetype.name = type_name
    issue.fields.status.name = status
    return issue


def _jira(transition_names):
    jira = MagicMock()
    jira.transitions.return_value = [{"id": str(i), "name": n}
                                     for i, n in enumerate(transition_names)]
    return jira


def test_transition_to_walks_path_and_counts_steps():
    jira = _jira(["To Review", "To Test", "Close"])
    res = transition_to(jira, _task_issue(), WF, "Testing", log=lambda _: None)
    assert res == TransitionResult(True, 2, "")
    assert jira.transition_issue.call_count == 2
    assert [c.args[1] for c in jira.transition_issue.call_args_list] == ["0", "1"]


def test_transition_to_no_path():
    jira = _jira([])
    res = transition_to(jira, _task_issue(), WF, "Open", log=lambda _: None)
    assert res.ok is False and res.steps == 0
    assert "нет пути" in res.error
    jira.transition_issue.assert_not_called()


def test_transition_to_unavailable_transition():
    jira = _jira([])
    res = transition_to(jira, _task_issue(), WF, "Testing", log=lambda _: None)
    assert res.ok is False
    assert "To Review" in res.error


def test_transition_to_unknown_type():
    res = transition_to(_jira([]), _task_issue(type_name="Epic"), WF, "Testing",
                        log=lambda _: None)
    assert res.ok is False and "Epic" in res.error


def test_assign_qa_assigns_reporter_tester():
    issue = _issue_with_reporter("tester1")
    res = assign_qa(issue, ["tester1"], "lead", log=lambda _: None)
    assert res == AssignResult(True, "tester1", "")
    issue.update.assert_called_once_with(assignee={"name": "tester1"})


def test_assign_qa_no_reporter():
    issue = MagicMock()
    issue.fields.reporter = None
    res = assign_qa(issue, ["tester1"], "lead", log=lambda _: None)
    assert res.ok is False and res.assignee is None
    issue.update.assert_not_called()


def test_assign_qa_empty_lead():
    issue = _issue_with_reporter("someone")
    res = assign_qa(issue, ["t1"], "", log=lambda _: None)
    assert res.ok is False and "QA-лид" in res.error


def test_transition_to_exception_reports_partial_steps():
    jira = _jira(["To Review", "To Test", "Close"])
    jira.transition_issue.side_effect = [None, RuntimeError("boom")]
    res = transition_to(jira, _task_issue(), WF, "Testing", log=lambda _: None)
    assert res.ok is False and res.steps == 1
    assert "boom" in res.error


def test_transition_to_already_at_target():
    jira = _jira([])
    res = transition_to(jira, _task_issue(status="Testing"), WF, "Testing",
                        log=lambda _: None)
    assert res == TransitionResult(True, 0, "")
    jira.transition_issue.assert_not_called()


def test_assign_qa_non_tester_reporter_gets_lead():
    issue = _issue_with_reporter("dev1")
    res = assign_qa(issue, ["tester1"], "lead", log=lambda _: None)
    assert res == AssignResult(True, "lead", "")
    issue.update.assert_called_once_with(assignee={"name": "lead"})


def test_assign_qa_update_raises():
    issue = _issue_with_reporter("tester1")
    issue.update.side_effect = RuntimeError("denied")
    res = assign_qa(issue, ["tester1"], "lead", log=lambda _: None)
    assert res.ok is False and "denied" in res.error


# ── конструктор правил: данные JIRA ──

from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402

from core import jira_client as jc  # noqa: E402

WF2 = {
    "Task": {"Open": {"Review": "r"}, "Review": {"Testing": "t"}, "Testing": {}},
    "Sub-task": {"Open": {"Closed": "c"}, "Closed": {}},
}


def test_should_assign_with_custom_qa_statuses():
    assert jc.should_assign("Task", "Review", qa_statuses=["Review"]) is True
    assert jc.should_assign("Task", "Testing", qa_statuses=["Review"]) is False
    assert jc.should_assign("Sub-task", "Review", qa_statuses=["Review"]) is False


def test_all_statuses_sorted_unique():
    assert jc.all_statuses(WF2) == ["Closed", "Open", "Review", "Testing"]


def _found(key, created, *components):
    return SimpleNamespace(raw={"key": key, "fields": {
        "created": created, "components": [{"name": c} for c in components]}})


def test_subtask_siblings_paginates_and_maps():
    calls = []

    def search(jql, startAt=0, maxResults=50, fields=None):
        calls.append((jql, startAt, maxResults, fields))
        if startAt == 0:
            return [_found(f"DEV-{i}", "2026-11-01T10:00:00.000+0300", "BE") for i in range(100)]
        return [_found("DEV-100", "2026-11-02T10:00:00.000+0300", "FE")]

    jira = SimpleNamespace(search_issues=search)
    out = jc.subtask_siblings(jira, "DEV-1")
    assert len(out) == 101
    assert out[-1] == {"key": "DEV-100", "created": "2026-11-02T10:00:00.000+0300", "components": ["FE"]}
    assert calls[0][0] == "parent = DEV-1 ORDER BY created ASC, key ASC"
    assert calls[0][3] == "components,created"
    assert [c[1] for c in calls] == [0, 100]


def _raw(key, type_, parent=None):
    f = {"issuetype": {"name": type_, "subtask": type_ == "Sub-task"}}
    if parent:
        f["parent"] = {"key": parent}
    return {"key": key, "fields": f}


def test_load_siblings_once_per_parent_and_errors(monkeypatch):
    seen, logs = [], []

    def fake(jira, parent):
        seen.append(parent)
        if parent == "DEV-9":
            raise RuntimeError("boom")
        return [{"key": "x"}]

    monkeypatch.setattr(jc, "subtask_siblings", fake)
    raws = [_raw("DEV-2", "Sub-task", "DEV-1"), _raw("DEV-3", "Sub-task", "DEV-1"),
            _raw("DEV-4", "Task"), _raw("DEV-10", "Sub-task", "DEV-9")]
    out = jc.load_siblings(object(), raws, logs.append)
    assert seen == ["DEV-1", "DEV-9"]
    assert out == {"DEV-1": [{"key": "x"}], "DEV-9": None}
    assert any("DEV-9" in line for line in logs)


@pytest.mark.parametrize("schema, expected", [
    ({"type": "option"}, ("list", False)),
    ({"type": "array", "items": "option"}, ("list", True)),
    ({"type": "array", "items": "component"}, ("list", True)),
    ({"type": "array", "items": "string"}, ("list", True)),
    ({"type": "user"}, ("list", False)),
    ({"type": "priority"}, ("list", False)),
    ({"type": "string"}, ("text", False)),
    ({"type": "number"}, ("unsupported", False)),
    ({"type": "datetime"}, ("unsupported", False)),
    ({"type": "array", "items": "issuelinks"}, ("unsupported", True)),
    (None, ("unsupported", False)),
])
def test_field_kind(schema, expected):
    assert jc.field_kind(schema) == expected


def test_base_catalog():
    cat = jc.base_catalog(WF2)
    ids = [f["id"] for f in cat]
    assert ids == ["issuetype", "components", "status", "labels", "priority", "fixVersions", "reporter",
                   "@subtask_order"]
    by = {f["id"]: f for f in cat}
    assert by["issuetype"]["values"] == ["Sub-task", "Task"]
    assert by["status"]["values"] == jc.all_statuses(WF2)
    assert by["labels"]["values"] is None and by["reporter"]["values"] is None
    assert by["@subtask_order"]["kind"] == "computed"
    assert {f["group"] for f in cat} == {"frequent", "computed"}


def _meta_field(fid, name, schema, allowed=None):
    raw = {"fieldId": fid, "name": name, "schema": schema}
    if allowed is not None:
        raw["allowedValues"] = allowed
    return SimpleNamespace(raw=raw)


def test_field_catalog_merges_issue_types():
    fields = {
        "1": [_meta_field("customfield_1", "Epic Status", {"type": "option"}, [{"value": "Open"}]),
              _meta_field("components", "Component/s", {"type": "array", "items": "component"}, [{"name": "BE"}])],
        "2": [_meta_field("customfield_1", "Epic Status", {"type": "option"}, [{"value": "Done"}]),
              _meta_field("customfield_2", "Story Points", {"type": "number"})],
    }
    jira = SimpleNamespace(
        project_issue_types=lambda p, startAt=0, maxResults=50: [SimpleNamespace(id="1"), SimpleNamespace(id="2")],
        project_issue_fields=lambda p, it, startAt=0, maxResults=50: fields[it] if startAt == 0 else [],
    )
    cat = jc.field_catalog(jira, ["DEV"], print)
    by = {f["id"]: f for f in cat}
    assert by["components"]["values"] == ["BE"]
    assert by["customfield_1"] == {"id": "customfield_1", "name": "Epic Status", "kind": "list", "multi": False,
                                   "values": ["Open", "Done"], "group": "project"}
    assert by["customfield_2"]["kind"] == "unsupported"


def test_field_catalog_falls_back_to_createmeta():
    def boom(*a, **k):
        raise RuntimeError("404")

    meta = {"projects": [{"issuetypes": [{"fields": {
        "customfield_3": {"name": "Flagged", "schema": {"type": "array", "items": "option"},
                          "allowedValues": [{"value": "Impediment"}]}}}]}]}
    jira = SimpleNamespace(project_issue_types=boom, createmeta=lambda **kw: meta)
    cat = jc.field_catalog(jira, ["DEV"], print)
    assert cat == [{"id": "customfield_3", "name": "Flagged", "kind": "list", "multi": True,
                    "values": ["Impediment"], "group": "project"}]


def test_merge_catalog_enriches_frequent_and_drops_duplicates():
    base = jc.base_catalog(WF2)
    cached = [
        {"id": "components", "name": "Component/s", "kind": "list", "multi": True, "values": ["BE", "FE"], "group": "project"},
        {"id": "issuetype", "name": "Issue Type", "kind": "list", "multi": False, "values": ["Epic"], "group": "project"},
        {"id": "customfield_1", "name": "Epic Status", "kind": "list", "multi": False, "values": ["Open"], "group": "project"},
    ]
    merged = jc.merge_catalog(base, cached)
    by = {f["id"]: f for f in merged}
    assert [f["id"] for f in merged].count("components") == 1
    assert by["components"]["values"] == ["BE", "FE"] and by["components"]["group"] == "frequent"
    assert by["components"]["name"] == "Компонент"
    assert by["issuetype"]["values"] == ["Sub-task", "Task"]      # матрица важнее кэша
    assert by["customfield_1"]["group"] == "project"
    assert merged[-1]["id"] == "customfield_1"
