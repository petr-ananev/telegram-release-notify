"""Конструктор правил: упорядоченный список «если все условия → статус».

Чистый модуль: работает с ``issue.raw`` (словарь из python-jira) и списком соседних
сабтасок, ничего не знает о JIRA-клиенте и UI.
"""
from __future__ import annotations

import copy
import re
import sys
from dataclasses import dataclass
from datetime import datetime

VERSION = 1
SUBTASK_ORDER = "@subtask_order"          # вычисляемое условие «порядок сабтаски»
SUMMARY_PREFIX = "@summary_prefix"        # вычисляемое поле «префикс названия» (BE, FE, AN, QA…)
PARENT_TYPE = "@parent_type"              # вычисляемое поле «тип родителя» (Bug, Task…)
DEFAULT_LABEL = "по умолчанию"            # имя «правила», когда сработало «иначе»
OPS = ("in", "not_in", "empty", "not_empty", "contains", "is")
VALUE_OPS = ("in", "not_in", "contains", "is")
ORDER_VALUES = ("first", "not_first")

_DEFAULT = {
    "version": VERSION,
    "rules": [
        {
            # у сабтасок нет статуса DEV Ready For Testing, поэтому Testing
            "name": "Сабтаски багов",
            "enabled": True,
            "conditions": [
                {"field": "issuetype", "label": "Тип задачи", "op": "in", "values": ["Sub-task"]},
                {"field": PARENT_TYPE, "label": "Тип родителя", "op": "in", "values": ["Bug"]},
            ],
            "target": "Testing",
        },
        {
            "name": "Лишние BE/FE-сабтаски",
            "enabled": True,
            "conditions": [
                {"field": "issuetype", "label": "Тип задачи", "op": "in", "values": ["Sub-task"]},
                {"field": SUMMARY_PREFIX, "label": "Префикс названия", "op": "in", "values": ["BE", "FE"]},
                {"field": SUBTASK_ORDER, "label": "Порядок сабтаски", "op": "is", "values": ["not_first"]},
            ],
            "target": "Testing",
        },
        {
            "name": "Сабтаски",
            "enabled": True,
            "conditions": [{"field": "issuetype", "label": "Тип задачи", "op": "in", "values": ["Sub-task"]}],
            "target": "Closed",
        },
        {
            "name": "Баги",
            "enabled": True,
            "conditions": [{"field": "issuetype", "label": "Тип задачи", "op": "in", "values": ["Bug"]}],
            "target": "DEV Ready For Testing",
        },
    ],
    "default": "Testing",
    "qa_statuses": ["Testing", "DEV Ready For Testing"],
}


def default_ruleset() -> dict:
    return copy.deepcopy(_DEFAULT)


@dataclass(frozen=True)
class Resolution:
    target: str | None      # None — «Не менять»
    rule: str               # имя сработавшего правила или DEFAULT_LABEL


# ── значения полей ──

def _flatten(value) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [v for item in value for v in _flatten(item)]
    if isinstance(value, dict):
        for k in ("name", "value", "key"):
            if value.get(k) not in (None, ""):
                return [str(value[k])]
        return []
    return [str(value)]


_PREFIX = re.compile(r"[\W\d_]*([^\W\d_]+)")


def summary_prefix(summary) -> str:
    """Первое слово названия заглавными: «BE - …», «[fe] …», «AN РП - …» → BE, FE, AN; нет слова — ""."""
    m = _PREFIX.match(summary or "")
    return m.group(1).upper() if m else ""


def field_values(fields: dict, field_id: str) -> list[str]:
    if field_id == SUMMARY_PREFIX:
        prefix = summary_prefix(fields.get("summary"))
        return [prefix] if prefix else []
    if field_id == PARENT_TYPE:
        # JIRA отдаёт родителя сабтаски с кратким fields, в нём есть issuetype
        parent = fields.get("parent") or {}
        return _flatten((parent.get("fields") or {}).get("issuetype"))
    return _flatten(fields.get(field_id))


def parent_key(raw: dict) -> str | None:
    parent = raw.get("fields", {}).get("parent") or {}
    return parent.get("key")


def is_subtask(raw: dict) -> bool:
    issuetype = raw.get("fields", {}).get("issuetype") or {}
    if "subtask" in issuetype:
        return bool(issuetype["subtask"])
    return issuetype.get("name") == "Sub-task"


# ── порядок сабтаски ──

def _created(value) -> datetime | None:
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%f%z")
    except (TypeError, ValueError):
        return None


def _key_number(key: str) -> int:
    try:
        return int(key.rsplit("-", 1)[1])
    except (IndexError, ValueError):
        return sys.maxsize


def _sort_key(item: dict):
    created = _created(item.get("created"))
    # неразобранная дата — в конец; при равенстве дат меньший номер ключа раньше
    return (created is None, created.timestamp() if created else 0, _key_number(item.get("key", "")))


def subtask_position(raw: dict, siblings: list | None) -> tuple[int, int] | None:
    """(1-based место, всего) среди сабтасок родителя с тем же префиксом названия; None — неприменимо.

    Префикс, а не компонент: компонент BackEnd стоит и на AN/QA-сабтасках.
    """
    if siblings is None or not is_subtask(raw) or not parent_key(raw):
        return None
    mine = summary_prefix(raw["fields"].get("summary"))
    if not mine:
        return None
    group = [s for s in siblings if summary_prefix(s.get("summary")) == mine]
    if not any(s.get("key") == raw.get("key") for s in group):
        group.append({"key": raw.get("key"), "created": raw["fields"].get("created"),
                      "summary": raw["fields"].get("summary")})
    group.sort(key=_sort_key)
    index = next(i for i, s in enumerate(group) if s.get("key") == raw.get("key"))
    return index + 1, len(group)


# ── условия и правила ──

def matches(cond: dict, raw: dict, siblings: list | None) -> bool:
    op = cond.get("op")
    wanted = [str(v) for v in cond.get("values") or []]
    if cond.get("field") == SUBTASK_ORDER:
        position = subtask_position(raw, siblings)
        if position is None or op != "is" or not wanted:
            return False
        actual = "first" if position[0] == 1 else "not_first"
        return actual in wanted
    values = field_values(raw.get("fields", {}), cond.get("field", ""))
    have = {v.casefold() for v in values}
    want = {v.casefold() for v in wanted}
    if op == "in":
        return bool(have & want)
    if op == "not_in":
        return not (have & want)
    if op == "empty":
        return not values
    if op == "not_empty":
        return bool(values)
    if op == "contains":
        return any(w in h for h in have for w in want)
    return False


def resolve(ruleset: dict, raw: dict, siblings: list | None = None) -> Resolution:
    for rule in ruleset.get("rules", []):
        if not rule.get("enabled", True):
            continue
        if all(matches(c, raw, siblings) for c in rule.get("conditions", [])):
            return Resolution(rule.get("target"), rule.get("name") or DEFAULT_LABEL)
    return Resolution(ruleset.get("default"), DEFAULT_LABEL)


def needs_siblings(ruleset: dict) -> bool:
    return any(c.get("field") == SUBTASK_ORDER
               for r in ruleset.get("rules", []) if r.get("enabled", True)
               for c in r.get("conditions", []))


# ── валидация ──

def _status_ok(value, statuses) -> bool:
    return value is None or (isinstance(value, str) and (statuses is None or value in statuses))


def validate(ruleset, statuses: list[str] | None = None) -> list[str]:
    """Тексты ошибок; пустой список — набор валиден. statuses=None — статусы не проверяются."""
    if not isinstance(ruleset, dict):
        return ["Набор правил должен быть объектом"]
    errors = []
    for key in ("version", "rules", "default", "qa_statuses"):
        if key not in ruleset:
            errors.append(f"Нет поля «{key}»")
    if errors:
        return errors
    if not isinstance(ruleset["rules"], list):
        return ["Поле «rules» должно быть списком"]
    for n, rule in enumerate(ruleset["rules"], 1):
        p = f"Правило {n}"
        if not isinstance(rule, dict):
            errors.append(f"{p}: должно быть объектом")
            continue
        if not str(rule.get("name") or "").strip():
            errors.append(f"{p}: пустое название")
        if not _status_ok(rule.get("target"), statuses):
            errors.append(f"{p}: неизвестный статус «{rule.get('target')}»")
        conditions = rule.get("conditions")
        if not isinstance(conditions, list):
            errors.append(f"{p}: условия должны быть списком")
            continue
        for m, c in enumerate(conditions, 1):
            if not isinstance(c, dict) or not str(c.get("field") or "").strip():
                errors.append(f"{p}, условие {m}: не выбрано поле")
                continue
            if c.get("op") not in OPS:
                errors.append(f"{p}, условие {m}: неизвестный оператор «{c.get('op')}»")
                continue
            values = c.get("values")
            if not isinstance(values, list):
                errors.append(f"{p}, условие {m}: значения должны быть списком")
            elif c["op"] in VALUE_OPS and not [v for v in values if str(v).strip()]:
                errors.append(f"{p}, условие {m}: не выбраны значения")
            elif c["field"] == SUBTASK_ORDER and (c["op"] != "is" or set(values) - set(ORDER_VALUES)):
                errors.append(f"{p}, условие {m}: порядок сабтаски — «первая» или «не первая»")
    if not _status_ok(ruleset["default"], statuses):
        errors.append(f"Иначе: неизвестный статус «{ruleset['default']}»")
    qa = ruleset["qa_statuses"]
    if not isinstance(qa, list) or not all(isinstance(s, str) and _status_ok(s, statuses) for s in qa):
        errors.append("QA-статусы: должны быть списком известных статусов")
    return errors


def load(data) -> dict:
    """Набор из settings.json; при отсутствии или ошибке — стандартный."""
    if data is None:
        return default_ruleset()
    errors = validate(data)
    if errors:
        print(f"rules in settings.json are invalid, using defaults: {errors[0]}", file=sys.stderr)
        return default_ruleset()
    return data
