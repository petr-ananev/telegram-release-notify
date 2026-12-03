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
