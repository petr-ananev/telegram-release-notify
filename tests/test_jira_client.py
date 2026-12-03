from unittest.mock import MagicMock

from core.jira_client import (
    QA_STATUSES, change_assignee, default_rules, find_path_to_target,
    load_workflow_matrix, pick_assignee, resolve_target, should_assign,
    target_status_for,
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
