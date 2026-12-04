import json
from collections import deque
from dataclasses import dataclass
from typing import Callable

from jira import JIRA, Issue, JIRAError

from .config import Config
from .resources import resource_path

Log = Callable[[str], None]

DEFAULT_RULES: list[tuple[str, str]] = [
    ("Bug", "DEV Ready For Testing"),
    ("Sub-task", "Closed"),
]
DEFAULT_TARGET = "Testing"
# Статусы, при переводе в которые тикет переназначается на QA.
QA_STATUSES: tuple[str, ...] = ("Testing", "DEV Ready For Testing")


def connect(cfg: Config) -> JIRA:
    return JIRA(f"https://{cfg.jira_host}",
                auth=(cfg.jira_username, cfg.jira_password),
                max_retries=0, timeout=15)


def load_workflow_matrix(log: Log = print) -> dict:
    try:
        with open(resource_path("core/workflow_matrix.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        log(f"Error loading workflow_matrix.json: {e}")
        return {}


def find_issues(jira: JIRA, tickets: list[str],
                log: Log = print) -> tuple[list[Issue], dict[str, str]]:
    """Возвращает (найденные issue, {ключ: текст ошибки} для остальных)."""
    issues, errors = [], {}
    for ticket in tickets:
        try:
            issues.append(jira.issue(ticket))
        except JIRAError as e:
            detail = e.status_code or e.text or "error"
            errors[ticket] = f"JIRA {detail}"
            log(f"Error getting issue {ticket}: {detail}")
        except Exception as e:
            errors[ticket] = str(e)
            log(f"Unexpected error for {ticket}: {e}")
    return issues, errors


def find_path_to_target(workflow_matrix: dict, issue_type: str,
                        current_status: str, target_status: str) -> list[str]:
    if issue_type not in workflow_matrix:
        return []
    if current_status == target_status:
        return [current_status]

    return _bfs_paths(workflow_matrix[issue_type], current_status).get(target_status, [])


def _all_statuses(workflow: dict) -> set[str]:
    return set(workflow) | {s for nxt in workflow.values() for s in nxt}


def _bfs_paths(workflow: dict, start: str) -> dict[str, list[str]]:
    paths = {start: [start]}
    queue = deque([start])
    while queue:
        status = queue.popleft()
        for nxt in workflow.get(status, {}):
            if nxt not in paths:
                paths[nxt] = paths[status] + [nxt]
                queue.append(nxt)
    return paths


def statuses_for(workflow_matrix: dict, issue_type: str, current: str) -> list[dict]:
    """Все статусы типа, кроме текущего: достижимые (по числу шагов), затем недостижимые."""
    if issue_type not in workflow_matrix:
        return []
    workflow = workflow_matrix[issue_type]
    statuses = _all_statuses(workflow) - {current}
    paths = _bfs_paths(workflow, current)
    reachable = sorted((s for s in statuses if s in paths),
                       key=lambda s: (len(paths[s]) - 1, s))
    unreachable = sorted(s for s in statuses if s not in paths)
    return ([{"status": s, "steps": len(paths[s]) - 1, "path": paths[s]} for s in reachable]
            + [{"status": s, "steps": None, "path": None} for s in unreachable])


def skip_reason(workflow_matrix: dict, issue_type: str, current: str,
                target: str) -> str | None:
    """Почему тикет по умолчанию не переводится; None — переводится."""
    if issue_type not in workflow_matrix:
        return "unknown_type"
    if current == target:
        return "already"
    if current not in _all_statuses(workflow_matrix[issue_type]):
        return "unknown_status"
    if not find_path_to_target(workflow_matrix, issue_type, current, target):
        return "no_path"
    return None


@dataclass
class TransitionResult:
    ok: bool
    steps: int = 0
    error: str = ""


def transition_to(jira: JIRA, issue: Issue, workflow_matrix: dict,
                  target_status: str, log: Log = print) -> TransitionResult:
    key = issue.key
    steps = 0
    try:
        issue_type = issue.fields.issuetype.name
        current_status = issue.fields.status.name

        if issue_type not in workflow_matrix:
            log(f"  Warning: {key} - issue type '{issue_type}' not in workflow matrix")
            return TransitionResult(False, 0, f"тип «{issue_type}» не описан в workflow_matrix.json")

        path = find_path_to_target(workflow_matrix, issue_type,
                                   current_status, target_status)
        if not path:
            log(f"  Warning: {key} - no path from '{current_status}' to '{target_status}'")
            return TransitionResult(False, 0, f"нет пути из «{current_status}» в «{target_status}»")

        for from_status, to_status in zip(path, path[1:]):
            transition_name = workflow_matrix[issue_type][from_status][to_status]
            transition_id = next((t["id"] for t in jira.transitions(issue)
                                  if t["name"] == transition_name), None)
            if not transition_id:
                log(f"  Warning: {key} - transition '{transition_name}' not available from {from_status}")
                return TransitionResult(
                    False, steps, f"переход «{transition_name}» недоступен из «{from_status}»")
            jira.transition_issue(issue, transition_id)
            log(f"  {key}: {from_status} -> {to_status}")
            steps += 1
            issue = jira.issue(key)
        return TransitionResult(True, steps, "")
    except Exception as e:
        log(f"  Warning: {key} - error changing status: {e}")
        return TransitionResult(False, steps, str(e)[:200])


def change_issue_status(jira: JIRA, issue: Issue, workflow_matrix: dict,
                        target_status: str, log: Log = print) -> bool:
    return transition_to(jira, issue, workflow_matrix, target_status, log).ok


def pick_assignee(issue: Issue, qa_testers: list[str], qa_lead: str) -> str | None:
    reporter = issue.fields.reporter.name if issue.fields.reporter else None
    if not reporter:
        return None
    return reporter if reporter in qa_testers else qa_lead


@dataclass
class AssignResult:
    ok: bool
    assignee: str | None = None
    error: str = ""


def assign_qa(issue: Issue, qa_testers: list[str], qa_lead: str,
              log: Log = print) -> AssignResult:
    """Назначает QA. Решение «назначать ли вообще» — на вызывающем."""
    try:
        if not issue.fields.reporter:
            log(f"  Warning: {issue.key} - no reporter found")
            return AssignResult(False, None, "у тикета нет репортера")
        assignee = pick_assignee(issue, qa_testers, qa_lead)
        if not assignee:
            log(f"  Warning: {issue.key} - QA lead not configured")
            return AssignResult(False, None, "не задан QA-лид")
        issue.update(assignee={"name": assignee})
        log(f"  {issue.key} assigned to {assignee}")
        return AssignResult(True, assignee, "")
    except Exception as e:
        log(f"  Warning: {issue.key} - error changing assignee: {e}")
        return AssignResult(False, None, str(e)[:200])


def change_assignee(issue: Issue, qa_testers: list[str], qa_lead: str,
                    log: Log = print) -> bool:
    if issue.fields.issuetype.name == "Sub-task":
        return True
    return assign_qa(issue, qa_testers, qa_lead, log).ok


def resolve_target(issue: Issue) -> tuple[str, str]:
    """(целевой статус, причина) по правилам по умолчанию."""
    issue_type = issue.fields.issuetype.name
    for rule_type, status in DEFAULT_RULES:
        if rule_type == issue_type:
            return status, rule_type
    return DEFAULT_TARGET, "по умолчанию"


def target_status_for(issue: Issue) -> str:
    return resolve_target(issue)[0]


def default_rules() -> dict:
    return {
        "rules": [{"type": t, "status": s} for t, s in DEFAULT_RULES],
        "default": DEFAULT_TARGET,
        "qa_statuses": list(QA_STATUSES),
    }


def should_assign(issue_type: str, effective_target: str, qa_statuses=QA_STATUSES) -> bool:
    return issue_type != "Sub-task" and effective_target in qa_statuses


# ── конструктор правил: данные JIRA ──

def all_statuses(workflow_matrix: dict) -> list[str]:
    """Все статусы всех типов из матрицы переходов, отсортированные."""
    return sorted({s for wf in workflow_matrix.values() for s in _all_statuses(wf)})


def subtask_siblings(jira: JIRA, parent_key: str) -> list[dict]:
    """Все сабтаски родителя: [{key, created, components}] (постранично)."""
    jql = f"parent = {parent_key} ORDER BY created ASC, key ASC"
    out, start, page = [], 0, 100
    while True:
        batch = jira.search_issues(jql, startAt=start, maxResults=page, fields="components,created")
        for issue in batch:
            fields = issue.raw.get("fields", {})
            out.append({"key": issue.raw.get("key"), "created": fields.get("created"),
                        "components": [c.get("name") for c in fields.get("components") or []]})
        if len(batch) < page:
            return out
        start += page


def load_siblings(jira: JIRA, raws: list[dict], log: Log = print) -> dict[str, list | None]:
    """Соседи для каждого родителя сабтасок; при ошибке JIRA — None (условие порядка будет ложным)."""
    from core import rules

    out: dict[str, list | None] = {}
    for raw in raws:
        parent = rules.parent_key(raw)
        if not parent or parent in out or not rules.is_subtask(raw):
            continue
        try:
            out[parent] = subtask_siblings(jira, parent)
        except Exception as e:
            out[parent] = None
            log(f"Не удалось загрузить сабтаски {parent}: {e}")
    return out


FREQUENT_FIELDS: list[tuple[str, str]] = [
    ("issuetype", "Тип задачи"),
    ("components", "Компонент"),
    ("status", "Статус сейчас"),
    ("labels", "Метки"),
    ("priority", "Приоритет"),
    ("fixVersions", "Fix Version/s"),
    ("reporter", "Репортер"),
]
_LIST_TYPES = {"issuetype", "status", "priority", "resolution", "option", "component", "version", "user",
               "string"}
_FREE_INPUT = {"labels", "reporter"}   # значения вводятся руками


def field_kind(schema: dict | None) -> tuple[str, bool]:
    """(list | text | unsupported, multi) по schema поля JIRA."""
    if not schema:
        return "unsupported", False
    kind = schema.get("type")
    if kind == "array":
        return ("list", True) if schema.get("items") in _LIST_TYPES else ("unsupported", True)
    if kind == "string":
        return "text", False
    if kind in _LIST_TYPES:
        return "list", False
    return "unsupported", False


def base_catalog(workflow_matrix: dict) -> list[dict]:
    """Частые поля + вычисляемое «Порядок сабтаски»; доступны и без JIRA."""
    values = {"issuetype": sorted(workflow_matrix), "status": all_statuses(workflow_matrix)}
    items = [{"id": fid, "name": name, "kind": "list", "multi": fid in ("components", "labels", "fixVersions"),
              "values": values.get(fid), "group": "frequent"} for fid, name in FREQUENT_FIELDS]
    items.append({"id": "@subtask_order", "name": "Порядок сабтаски", "kind": "computed", "multi": False,
                  "values": ["first", "not_first"], "group": "computed"})
    return items


def _allowed(values) -> list[str] | None:
    if values is None:
        return None
    out = []
    for v in values:
        label = v.get("name") or v.get("value") if isinstance(v, dict) else str(v)
        if label and label not in out:
            out.append(label)
    return out


def _add_field(acc: dict, fid: str, name: str, schema, allowed) -> None:
    kind, multi = field_kind(schema)
    values = None if fid in _FREE_INPUT else _allowed(allowed)
    item = acc.setdefault(fid, {"id": fid, "name": name, "kind": kind, "multi": multi,
                                "values": values, "group": "project"})
    if values and item["values"] is not None:
        item["values"] += [v for v in values if v not in item["values"]]
    elif values and item["values"] is None:
        item["values"] = values


def _paged(fetch) -> list:
    out, start = [], 0
    while True:
        batch = list(fetch(start))
        out += batch
        if len(batch) < 50:
            return out
        start += 50


def field_catalog(jira: JIRA, project_keys: list[str], log: Log = print) -> list[dict]:
    """Поля проектов из createmeta: [{id, name, kind, multi, values, group: "project"}]."""
    acc: dict[str, dict] = {}
    for project in project_keys:
        try:
            types = _paged(lambda s: jira.project_issue_types(project, startAt=s, maxResults=50))
            for it in types:
                for f in _paged(lambda s: jira.project_issue_fields(project, it.id, startAt=s, maxResults=50)):
                    raw = f.raw
                    _add_field(acc, raw.get("fieldId"), raw.get("name"), raw.get("schema"),
                               raw.get("allowedValues"))
        except Exception as e:
            log(f"createmeta per issue type unavailable for {project} ({e}), using legacy createmeta")
            meta = jira.createmeta(projectKeys=project, expand="projects.issuetypes.fields")
            for proj in meta.get("projects", []):
                for it in proj.get("issuetypes", []):
                    for fid, f in it.get("fields", {}).items():
                        _add_field(acc, fid, f.get("name"), f.get("schema"), f.get("allowedValues"))
    return list(acc.values())


def merge_catalog(base: list[dict], cached: list[dict]) -> list[dict]:
    """Базовый каталог + кэш полей проекта: частые поля получают значения из кэша, если своих нет."""
    by_id = {f["id"]: f for f in cached}
    merged = []
    for item in base:
        extra = by_id.get(item["id"])
        if extra and item["values"] is None and item["id"] not in _FREE_INPUT:
            item = {**item, "values": extra.get("values")}
        merged.append(item)
    known = {f["id"] for f in base}
    return merged + [f for f in cached if f["id"] not in known]

