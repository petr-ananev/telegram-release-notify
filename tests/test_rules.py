import pytest

from core import rules
from core.rules import Resolution

BE, FE = "Talys.SDE.BackEnd", "Talys.SDE.FrontEnd"
STATUSES = ["Closed", "DEV Ready For Testing", "In Progress", "Review", "Testing"]


def raw(key="DEV-1", type_="Task", components=(), parent=None, created="2026-11-01T10:00:00.000+0300",
        parent_type=None, **fields):
    f = {
        "issuetype": {"name": type_, "subtask": type_ == "Sub-task"},
        "components": [{"name": c} for c in components],
        "created": created,
        "summary": "Fix export",
        **fields,
    }
    if parent:
        f["parent"] = {"key": parent}
        if parent_type:
            # как в JIRA: родитель сабтаски приходит с кратким fields (summary, status, issuetype…)
            f["parent"]["fields"] = {"summary": "Parent", "issuetype": {"name": parent_type, "subtask": False}}
    return {"key": key, "fields": f}


T1, T2, T3 = "2026-11-01T10:00:00.000+0300", "2026-11-02T10:00:00.000+0300", "2026-11-03T10:00:00.000+0300"


def sib(key, created, summary, *components):
    return {"key": key, "created": created, "summary": summary, "components": list(components)}


def sub(key, summary, created, parent="DEV-1", components=(), parent_type=None):
    return raw(key, "Sub-task", components, parent=parent, created=created, summary=summary,
               parent_type=parent_type)


# Сабтаски DEV-83968 как в JIRA: компонент BackEnd стоит и на AN, и на QA
DEV_83968 = [sib("DEV-84009", T1, "AN - роль", BE), sib("DEV-84316", T2, "FE - роль", FE),
             sib("DEV-84317", T2, "BE - роль", BE), sib("DEV-84318", T2, "QA - роль", BE)]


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


# ── префикс названия ──

@pytest.mark.parametrize("summary, expected", [
    ("BE - Ролевая модель", "BE"),
    ("BE Параллельная работа", "BE"),
    ("fe - кнопка", "FE"),
    ("AN РП - Параллельная работа", "AN"),
    ("[BE] fix", "BE"),
    ("BE/FE - общее", "BE"),
    ("1. QA - тест", "QA"),
    ("", ""),
    (None, ""),
])
def test_summary_prefix(summary, expected):
    assert rules.summary_prefix(summary) == expected


def test_summary_prefix_condition():
    be_fe = cond(rules.SUMMARY_PREFIX, "in", "BE", "FE")
    assert rules.matches(be_fe, raw(summary="BE - x"), None)
    assert rules.matches(be_fe, raw(summary="fe x"), None)
    assert not rules.matches(be_fe, raw(summary="QA - x"), None)
    assert rules.matches(cond(rules.SUMMARY_PREFIX, "not_in", "BE"), raw(summary="QA - x"), None)
    assert rules.matches(cond(rules.SUMMARY_PREFIX, "empty"), raw(summary=""), None)


# ── тип родителя ──

@pytest.mark.parametrize("issue, expected", [
    (sub("DEV-2", "BE - x", T1, parent_type="Bug"), ["Bug"]),
    (sub("DEV-2", "BE - x", T1, parent_type="New Feature"), ["New Feature"]),
    (sub("DEV-2", "BE - x", T1), []),                                    # родитель без fields
    (raw("DEV-2", "Task"), []),                                          # нет родителя
])
def test_parent_type_values(issue, expected):
    assert rules.field_values(issue["fields"], rules.PARENT_TYPE) == expected


def test_parent_type_condition():
    bug_parent = cond(rules.PARENT_TYPE, "in", "bug")
    assert rules.matches(bug_parent, sub("DEV-2", "BE - x", T1, parent_type="Bug"), None)
    assert not rules.matches(bug_parent, sub("DEV-2", "BE - x", T1, parent_type="Task"), None)
    assert not rules.matches(bug_parent, raw("DEV-2", "Bug"), None)
    assert rules.matches(cond(rules.PARENT_TYPE, "empty"), raw("DEV-2", "Task"), None)


# ── порядок сабтаски ──

def test_position_first_by_created():
    me = sub("DEV-11", "BE - b", T2)
    siblings = [sib("DEV-10", T1, "BE - a"), sib("DEV-11", T2, "BE - b")]
    assert rules.subtask_position(me, siblings) == (2, 2)


def test_position_equal_created_lower_key_number_wins():
    me = sub("DEV-10", "BE - b", T1)
    siblings = [sib("DEV-9", T1, "BE - a"), sib("DEV-10", T1, "BE - b")]
    assert rules.subtask_position(me, siblings) == (2, 2)


def test_position_counts_only_same_summary_prefix():
    # DEV-83968: у AN и QA тоже компонент BackEnd, но порядок считается только среди BE
    me = sub("DEV-84317", "BE - роль", T2, components=[BE])
    assert rules.subtask_position(me, DEV_83968) == (1, 1)


def test_position_adds_self_when_missing_from_siblings():
    me = sub("DEV-12", "BE - c", T3)
    assert rules.subtask_position(me, [sib("DEV-10", T1, "BE - a")]) == (2, 2)


@pytest.mark.parametrize("issue, siblings", [
    (raw("DEV-2", "Task", summary="BE - x"), []),                        # не сабтаска
    (sub("DEV-2", "", T1), []),                                          # без префикса
    (sub("DEV-2", "BE - x", T1), None),                                  # соседи не загружены
    (raw("DEV-2", "Sub-task", summary="BE - x"), []),                    # без родителя
])
def test_position_none(issue, siblings):
    assert rules.subtask_position(issue, siblings) is None


def test_subtask_order_condition():
    first = sub("DEV-10", "BE - a", T1)
    second = sub("DEV-11", "BE - b", T2)
    siblings = [sib("DEV-10", T1, "BE - a"), sib("DEV-11", T2, "BE - b")]
    is_first = cond(rules.SUBTASK_ORDER, "is", "first")
    not_first = cond(rules.SUBTASK_ORDER, "is", "not_first")
    assert rules.matches(is_first, first, siblings) and not rules.matches(not_first, first, siblings)
    assert rules.matches(not_first, second, siblings) and not rules.matches(is_first, second, siblings)
    task = raw("DEV-3", "Task", summary="BE - x")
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
    two = [sib("DEV-10", T1, "BE - a"), sib("DEV-11", T2, "BE - b"), sib("DEV-12", T3, "QA - c")]
    assert rules.resolve(rs, raw(type_="Bug")).target == "DEV Ready For Testing"
    assert rules.resolve(rs, raw(type_="Task")).target == "Testing"
    assert rules.resolve(rs, raw(type_="Improvement")).rule == rules.DEFAULT_LABEL
    single = sub("DEV-10", "BE - a", T1)
    assert rules.resolve(rs, single, [sib("DEV-10", T1, "BE - a")]) == Resolution("Closed", "Сабтаски")
    assert rules.resolve(rs, sub("DEV-10", "BE - a", T1), two).target == "Closed"
    second = sub("DEV-11", "BE - b", T2)
    assert rules.resolve(rs, second, two) == Resolution("Testing", "Лишние BE/FE-сабтаски")
    assert rules.resolve(rs, sub("DEV-12", "QA - c", T3), two).target == "Closed"


def test_default_ruleset_closes_single_be_and_fe_next_to_an_and_qa():
    rs = rules.default_ruleset()
    for key, summary, component in (("DEV-84316", "FE - роль", FE), ("DEV-84317", "BE - роль", BE)):
        me = sub(key, summary, T2, components=[component])
        assert rules.resolve(rs, me, DEV_83968) == Resolution("Closed", "Сабтаски")


def test_default_ruleset_keeps_bug_subtasks_open():
    rs = rules.default_ruleset()
    bug_rule = Resolution("Testing", "Сабтаски багов")
    two = [sib("DEV-10", T1, "BE - a"), sib("DEV-11", T2, "BE - b")]
    assert rules.resolve(rs, sub("DEV-10", "BE - a", T1, parent_type="Bug"), two) == bug_rule
    assert rules.resolve(rs, sub("DEV-11", "BE - b", T2, parent_type="Bug"), two) == bug_rule
    assert rules.resolve(rs, sub("DEV-12", "QA - c", T3, parent_type="Bug"), two) == bug_rule
    # сабтаски остальных родителей закрываются как раньше
    assert rules.resolve(rs, sub("DEV-10", "BE - a", T1, parent_type="Task"), two) == Resolution("Closed", "Сабтаски")
    assert rules.resolve(rs, sub("DEV-10", "BE - a", T1, parent_type="New Feature"), two).target == "Closed"


def _default_rule(name):
    return next(r for r in rules.default_ruleset()["rules"] if r["name"] == name)


def test_default_ruleset_uses_summary_prefix_not_components():
    cond_fields = [c["field"] for c in _default_rule("Лишние BE/FE-сабтаски")["conditions"]]
    assert rules.SUMMARY_PREFIX in cond_fields and "components" not in cond_fields


def test_default_ruleset_is_a_fresh_copy():
    a = rules.default_ruleset()
    a["rules"].clear()
    assert rules.default_ruleset()["rules"]


def test_needs_siblings():
    rs = rules.default_ruleset()
    assert rules.needs_siblings(rs)
    for r in rs["rules"]:
        if r["name"] == "Лишние BE/FE-сабтаски":
            r["enabled"] = False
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
