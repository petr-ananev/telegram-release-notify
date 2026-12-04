import pytest

from core import rules
from core.rules import Resolution

BE, FE = "Talys.SDE.BackEnd", "Talys.SDE.FrontEnd"
STATUSES = ["Closed", "DEV Ready For Testing", "In Progress", "Review", "Testing"]


def raw(key="DEV-1", type_="Task", components=(), parent=None, created="2026-11-01T10:00:00.000+0300",
        **fields):
    f = {
        "issuetype": {"name": type_, "subtask": type_ == "Sub-task"},
        "components": [{"name": c} for c in components],
        "created": created,
        "summary": "Fix export",
        **fields,
    }
    if parent:
        f["parent"] = {"key": parent}
    return {"key": key, "fields": f}


def sib(key, created, *components):
    return {"key": key, "created": created, "components": list(components)}


def cond(field, op, *values, label=None):
    return {"field": field, "label": label or field, "op": op, "values": list(values)}


def ruleset(*rule_list, default="Testing", qa=("Testing",)):
    return {"version": 1, "rules": list(rule_list), "default": default, "qa_statuses": list(qa)}


def rule(name, target, *conditions, enabled=True):
    return {"name": name, "enabled": enabled, "conditions": list(conditions), "target": target}


# ── значения полей ──

@pytest.mark.parametrize("value, expected", [
    (None, []),
    ("x", ["x"]),
    (3, ["3"]),
    ({"name": "Bug"}, ["Bug"]),
    ({"value": "Opt"}, ["Opt"]),
    ({"key": "K"}, ["K"]),
    ([{"name": "A"}, {"name": "B"}], ["A", "B"]),
    (["l1", "l2"], ["l1", "l2"]),
    ("", []),
    ([], []),
])
def test_field_values(value, expected):
    assert rules.field_values({"f": value}, "f") == expected


def test_field_values_missing_field():
    assert rules.field_values({}, "nope") == []


# ── операторы ──

def test_in_is_case_insensitive_and_not_in_inverse():
    r = raw(components=[BE])
    assert rules.matches(cond("components", "in", "talys.sde.backend"), r, None)
    assert not rules.matches(cond("components", "not_in", "TALYS.SDE.BACKEND"), r, None)
    assert rules.matches(cond("components", "not_in", FE), r, None)


def test_in_matches_any_value_of_multi_field():
    r = raw(components=[BE, "Other"])
    assert rules.matches(cond("components", "in", FE, "other"), r, None)


def test_empty_and_not_empty():
    assert rules.matches(cond("components", "empty"), raw(), None)
    assert not rules.matches(cond("components", "not_empty"), raw(), None)
    assert rules.matches(cond("components", "not_empty"), raw(components=[BE]), None)


def test_contains_substring_case_insensitive():
    assert rules.matches(cond("summary", "contains", "EXPORT"), raw(), None)
    assert not rules.matches(cond("summary", "contains", "import"), raw(), None)


def test_unknown_op_never_matches():
    assert not rules.matches(cond("summary", "regex", "x"), raw(), None)


# ── порядок сабтаски ──

def test_position_first_by_created():
    me = raw("DEV-11", "Sub-task", [BE], parent="DEV-1", created="2026-11-02T10:00:00.000+0300")
    siblings = [sib("DEV-10", "2026-11-01T10:00:00.000+0300", BE), sib("DEV-11", "2026-11-02T10:00:00.000+0300", BE)]
    assert rules.subtask_position(me, siblings) == (2, 2)


def test_position_equal_created_lower_key_number_wins():
    t = "2026-11-01T10:00:00.000+0300"
    me = raw("DEV-10", "Sub-task", [BE], parent="DEV-1", created=t)
    siblings = [sib("DEV-9", t, BE), sib("DEV-10", t, BE)]
    assert rules.subtask_position(me, siblings) == (2, 2)


def test_position_counts_only_shared_components():
    me = raw("DEV-12", "Sub-task", [BE], parent="DEV-1", created="2026-11-03T10:00:00.000+0300")
    siblings = [sib("DEV-10", "2026-11-01T10:00:00.000+0300", FE), sib("DEV-12", "2026-11-03T10:00:00.000+0300", BE)]
    assert rules.subtask_position(me, siblings) == (1, 1)


def test_position_adds_self_when_missing_from_siblings():
    me = raw("DEV-12", "Sub-task", [BE], parent="DEV-1", created="2026-11-03T10:00:00.000+0300")
    assert rules.subtask_position(me, [sib("DEV-10", "2026-11-01T10:00:00.000+0300", BE)]) == (2, 2)


@pytest.mark.parametrize("issue, siblings", [
    (raw("DEV-2", "Task", [BE]), []),                                    # не сабтаска
    (raw("DEV-2", "Sub-task", [], parent="DEV-1"), []),                  # без компонентов
    (raw("DEV-2", "Sub-task", [BE], parent="DEV-1"), None),              # соседи не загружены
    (raw("DEV-2", "Sub-task", [BE]), []),                                # без родителя
])
def test_position_none(issue, siblings):
    assert rules.subtask_position(issue, siblings) is None


def test_subtask_order_condition():
    first = raw("DEV-10", "Sub-task", [BE], parent="DEV-1", created="2026-11-01T10:00:00.000+0300")
    second = raw("DEV-11", "Sub-task", [BE], parent="DEV-1", created="2026-11-02T10:00:00.000+0300")
    siblings = [sib("DEV-10", "2026-11-01T10:00:00.000+0300", BE), sib("DEV-11", "2026-11-02T10:00:00.000+0300", BE)]
    is_first = cond(rules.SUBTASK_ORDER, "is", "first")
    not_first = cond(rules.SUBTASK_ORDER, "is", "not_first")
    assert rules.matches(is_first, first, siblings) and not rules.matches(not_first, first, siblings)
    assert rules.matches(not_first, second, siblings) and not rules.matches(is_first, second, siblings)
    task = raw("DEV-3", "Task", [BE])
    assert not rules.matches(is_first, task, []) and not rules.matches(not_first, task, [])


# ── resolve ──

def test_first_matching_enabled_rule_wins():
    rs = ruleset(
        rule("off", "Review", cond("issuetype", "in", "Task"), enabled=False),
        rule("tasks", "Closed", cond("issuetype", "in", "Task")),
        rule("also tasks", "In Progress", cond("issuetype", "in", "Task")),
    )
    assert rules.resolve(rs, raw()) == Resolution("Closed", "tasks")


def test_rule_without_conditions_always_matches():
    assert rules.resolve(ruleset(rule("all", "Review")), raw()) == Resolution("Review", "all")


def test_default_when_nothing_matches_and_null_target():
    rs = ruleset(rule("bugs", None, cond("issuetype", "in", "Bug")), default=None)
    assert rules.resolve(rs, raw()) == Resolution(None, rules.DEFAULT_LABEL)
    assert rules.resolve(rs, raw(type_="Bug")) == Resolution(None, "bugs")


def test_default_ruleset_behaviour():
    rs = rules.default_ruleset()
    t1, t2 = "2026-11-01T10:00:00.000+0300", "2026-11-02T10:00:00.000+0300"
    two = [sib("DEV-10", t1, BE), sib("DEV-11", t2, BE)]
    assert rules.resolve(rs, raw(type_="Bug")).target == "DEV Ready For Testing"
    assert rules.resolve(rs, raw(type_="Task")).target == "Testing"
    assert rules.resolve(rs, raw(type_="Improvement")).rule == rules.DEFAULT_LABEL
    single = raw("DEV-10", "Sub-task", [BE], parent="DEV-1", created=t1)
    assert rules.resolve(rs, single, [sib("DEV-10", t1, BE)]) == Resolution("Closed", "Сабтаски")
    first = raw("DEV-10", "Sub-task", [BE], parent="DEV-1", created=t1)
    assert rules.resolve(rs, first, two).target == "Closed"
    second = raw("DEV-11", "Sub-task", [BE], parent="DEV-1", created=t2)
    assert rules.resolve(rs, second, two) == Resolution("Testing", "Лишние BE/FE-сабтаски")
    other = raw("DEV-12", "Sub-task", ["Talys.SDE.Engine"], parent="DEV-1", created=t2)
    assert rules.resolve(rs, other, two).target == "Closed"


def test_default_ruleset_is_a_fresh_copy():
    a = rules.default_ruleset()
    a["rules"].clear()
    assert rules.default_ruleset()["rules"]


def test_needs_siblings():
    rs = rules.default_ruleset()
    assert rules.needs_siblings(rs)
    rs["rules"][0]["enabled"] = False
    assert not rules.needs_siblings(rs)


# ── validate / load ──

def test_validate_default_ok():
    assert rules.validate(rules.default_ruleset(), STATUSES) == []


@pytest.mark.parametrize("mutate, fragment", [
    (lambda rs: rs["rules"][0]["conditions"][0].update(op="regex"), "Правило 1"),
    (lambda rs: rs["rules"][1]["conditions"][0].update(values=[]), "Правило 2"),
    (lambda rs: rs["rules"][2].update(name="  "), "Правило 3"),
    (lambda rs: rs["rules"][2].update(target="Nope"), "Nope"),
    (lambda rs: rs.update(default="Nope"), "Иначе"),
    (lambda rs: rs.update(qa_statuses=["Nope"]), "QA-статусы"),
    (lambda rs: rs.update(qa_statuses="Testing"), "QA-статусы"),
    (lambda rs: rs.pop("rules"), "rules"),
    (lambda rs: rs["rules"][0]["conditions"][0].update(field=""), "Правило 1"),
])
def test_validate_errors(mutate, fragment):
    rs = rules.default_ruleset()
    mutate(rs)
    errors = rules.validate(rs, STATUSES)
    assert errors and any(fragment in e for e in errors)


def test_validate_without_statuses_skips_status_checks():
    rs = rules.default_ruleset()
    rs["default"] = "Whatever"
    assert rules.validate(rs) == []


def test_validate_non_dict():
    assert rules.validate("x", STATUSES)


def test_empty_ops_need_no_values():
    rs = ruleset(rule("r", "Testing", cond("components", "empty")))
    assert rules.validate(rs, STATUSES) == []


@pytest.mark.parametrize("data", [None, "x", {"version": 1}, {"rules": "nope"}])
def test_load_falls_back_to_default(data, capsys):
    assert rules.load(data) == rules.default_ruleset()


def test_load_keeps_valid_custom():
    rs = ruleset(rule("r", "Review", cond("issuetype", "in", "Task")), default=None)
    assert rules.load(rs) == rs


def test_parent_key():
    assert rules.parent_key(raw(parent="DEV-1")) == "DEV-1"
    assert rules.parent_key(raw()) is None
