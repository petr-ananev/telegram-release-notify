# Rules Constructor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> Executed inline by the plan author with TDD. Each task pins the interfaces and the exact test assertions; the code itself lives in the task's commit.

**Goal:** Replace the hard-coded status rules with a user-editable ordered rule list ("if all conditions → status"), evaluated on JIRA fields plus a computed "subtask order" condition, shared by the UI and the CLI.

**Architecture:** `core/rules.py` is a pure evaluator and validator over `issue.raw` dicts. `core/jira_client.py` adds the JIRA data it needs: sibling subtasks via JQL, and the field catalog via createmeta. `app/api.py` stores the ruleset in `settings.json`, computes targets on search, and serves preview, save, import/export and field refresh. The frontend gets a card-based editor (`js/rules.js` + `js/rules-model.js` + `js/rule-popover.js`). After a save, the run screen re-targets its rows.

**Tech Stack:** Python 3.13, python-jira 3.10.5, pywebview 5.4 (file dialogs), pytest; vanilla ES modules, vitest + jsdom.

Spec: `docs/superpowers/specs/2026-12-04-rules-constructor-design.md`.

## File map

| File | Responsibility |
|---|---|
| `core/rules.py` (create) | Ruleset model, defaults, value normalization, operators, subtask order, `resolve`, `validate`, `load` |
| `core/jira_client.py` (modify) | Remove `DEFAULT_RULES`, `DEFAULT_TARGET`, `QA_STATUSES`, `resolve_target`, `target_status_for`, `default_rules`. `should_assign(type, target, qa_statuses)`. Add `all_statuses`, `subtask_siblings`, `load_siblings`, `base_catalog`, `field_catalog` |
| `core/config.py` (modify) | `Config.rules` (via `rules.load`) and `Config.jira_fields`, file-only |
| `app/api.py` (modify) | Search uses rules; `get_rules`, `save_rules`, `preview_rules`, `refresh_jira_fields`, `export_rules`, `import_rules` |
| `release_notify.py` (modify) | CLI targets via `rules.resolve` |
| `app/web/js/rules-model.js` (create) | Pure helpers: operators per kind, chip text, defaults for new rules/conditions, reorder, dirty check |
| `app/web/js/rule-popover.js` (create) | Popovers: condition editor, field picker, simple option list (statuses) |
| `app/web/js/rules.js` (rewrite) | Screen 02 controller |
| `app/web/js/run.js` (modify) | `rule_keep` text, `applyRetarget(rows)` |
| `app/web/js/main.js` (modify) | Wire `rules.init({ onSaved: run.applyRetarget })` |
| `app/web/index.html`, `styles/screens.css` (modify) | Markup and styles for screen 02 |
| tests | `tests/test_rules.py` (new), `tests/test_jira_client.py`, `tests/test_config.py`, `tests/test_api.py`, `app/web/__tests__/rules-model.test.js` (new), `rule-popover.test.js` (new), `rules.test.js` (rewrite), `run.test.js`, `test-setup.js` |

---

### Task 1: `core/rules.py` — evaluator

**Interfaces**

```python
VERSION = 1
SUBTASK_ORDER = "@subtask_order"
DEFAULT_LABEL = "по умолчанию"          # rule name shown when no rule matched

def default_ruleset() -> dict           # spec "Стандартный набор", fresh copy each call

@dataclass(frozen=True)
class Resolution:
    target: str | None                  # None = «Не менять»
    rule: str                           # rule name or DEFAULT_LABEL

def field_values(fields: dict, field_id: str) -> list[str]
def parent_key(raw: dict) -> str | None
def is_subtask(raw: dict) -> bool        # fields.issuetype.subtask, else name == "Sub-task"
def subtask_position(raw, siblings) -> tuple[int, int] | None   # (1-based index, count) among same-component siblings
def matches(cond: dict, raw: dict, siblings: list | None) -> bool
def resolve(ruleset: dict, raw: dict, siblings: list | None = None) -> Resolution
def needs_siblings(ruleset: dict) -> bool
def validate(ruleset, statuses: list[str] | None = None) -> list[str]   # statuses=None → skip status checks
def load(data) -> dict                   # valid ruleset or default_ruleset() (+ stderr note)
```

`siblings` holds items `{"key": "DEV-1", "created": "2026-11-02T10:11:12.000+0300", "components": ["Talys.SDE.BackEnd"]}`. If the issue itself is missing from the list, it is added from its own fields.

- [ ] **Step 1: Failing tests** `tests/test_rules.py`. The `raw()` helper builds `{"key", "fields": {...}}`.
  - `field_values`: `None` → `[]`; `"x"` → `["x"]`; `3` → `["3"]`; `{"name": "Bug"}` → `["Bug"]`; `{"value": "Opt"}` → `["Opt"]`; `[{"name": "A"}, {"name": "B"}]` → `["A", "B"]`; `["l1", "l2"]` → `["l1", "l2"]`; missing field → `[]`.
  - Operators on `components`: `in ["talys.sde.backend"]` is true (case-insensitive); `not_in` is the inverse; `empty` / `not_empty` on `[]`; `contains` on summary `"Fix export"` with `["EXPORT"]` is true.
  - `subtask_position`:
    - first by `created`; equal `created` → lower key number wins (`DEV-9` < `DEV-10`);
    - only siblings sharing a component count;
    - single subtask → `(1, 1)`;
    - not a subtask, no components or `siblings is None` → `None`.
  - `@subtask_order`:
    - `is ["first"]` / `is ["not_first"]` follow the position;
    - when the position is `None` both are false.
  - `resolve`:
    - first matching enabled rule wins;
    - disabled rules are skipped;
    - a rule without conditions always matches;
    - no match → `Resolution(default, "по умолчанию")`;
    - `target None` comes through as is.
  - Default ruleset on typical issues:
    - Bug → `DEV Ready For Testing`;
    - Task → `Testing`;
    - single BE subtask → `Closed` («Сабтаски»);
    - second BE subtask → `Testing` («Лишние BE/FE-сабтаски»);
    - first BE subtask with 2 → `Closed`.
  - `needs_siblings`: true for the default set, false after disabling rule 1.
  - `validate`:
    - messages are prefixed with «Правило N:» (1-based) or «Иначе:» / «QA-статусы:»;
    - `[]` for the default set;
    - messages for: unknown op, empty values for `in`, empty rule name, target not in statuses, bad `qa_statuses`, missing keys, non-dict input.
  - `load`:
    - `None`, `"x"` or an invalid dict → default (equal to `default_ruleset()`);
    - a valid custom set is returned unchanged.
- [ ] **Step 2:** `python -m pytest tests/test_rules.py -q` → FAIL (module missing).
- [ ] **Step 3:** Implement `core/rules.py`. Parse `created` with `datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%f%z")`; a value that does not parse sorts last.
- [ ] **Step 4:** Tests pass.
- [ ] **Step 5:** Commit `feat(rules): rule evaluator with subtask order condition`.

### Task 2: `core/jira_client.py` — JIRA data, remove old rules

**Interfaces**

```python
def should_assign(issue_type: str, effective_target: str, qa_statuses) -> bool
def all_statuses(workflow_matrix: dict) -> list[str]                # sorted union over types
def subtask_siblings(jira, parent_key: str) -> list[dict]          # JQL parent = K ORDER BY created ASC, key ASC; fields components,created; paginated by 100
def load_siblings(jira, raws: list[dict], log) -> dict[str, list | None]   # per distinct parent of subtasks; error → None + log line
FREQUENT_FIELDS: list[tuple[str, str]]   # issuetype Тип задачи, components Компонент, status Статус сейчас, labels Метки, priority Приоритет, fixVersions Fix Version/s, reporter Репортер
def field_kind(schema: dict | None) -> tuple[str, bool]            # (list|text|unsupported, multi)
def base_catalog(workflow_matrix: dict) -> list[dict]               # frequent + computed; issuetype/status values from matrix
def field_catalog(jira, project_keys: list[str], log) -> list[dict] # group "project", excludes frequent ids
```

A catalog item looks like `{"id", "name", "kind", "multi", "values": list | None, "group"}`. `field_kind`:

- `list`: `issuetype`, `status`, `priority`, `resolution`, `option`, `component`, `version`, `user`, `array` of `option`/`component`/`version`/`user`/`string`;
- `text`: `string`;
- everything else: `unsupported`.

`labels` (array of string) → `list` with `values None`, `reporter`/`user` → `values None`.

`field_catalog`:

- calls `jira.project_issue_types(p)`, then pages `jira.project_issue_fields(p, it.id, startAt, maxResults=50)` and reads `f.raw` (`fieldId`, `name`, `schema`, `allowedValues`);
- on any exception it falls back to `jira.createmeta(projectKeys=p, expand="projects.issuetypes.fields")`;
- merges by id with a union of values; allowed value → `name` or `value`.

- [ ] **Step 1: Failing tests** in `tests/test_jira_client.py`. Remove the tests of the deleted API (`resolve_target`, `target_status_for`, `default_rules`, `QA_STATUSES` import). Rewrite `test_should_assign` with an explicit `qa_statuses`. Add:
  - `all_statuses(WF)` is sorted and unique.
  - `subtask_siblings`: the fake `search_issues` returns 2 pages (100 + 1); the result holds 101 items with key, created and component names; the JQL string is exactly `parent = DEV-1 ORDER BY created ASC, key ASC`.
  - `load_siblings`: one call per distinct parent; non-subtasks are ignored; an exception → `None` for that parent plus a logged line.
  - `field_kind` table: option → `("list", False)`, `array/option` → `("list", True)`, string → `("text", False)`, number → `("unsupported", False)`, `None` → `("unsupported", False)`.
  - `base_catalog`: ids start with the 7 frequent ones plus `@subtask_order`; `issuetype` values are the matrix types; `status` values are `all_statuses`; `labels.values is None`.
  - `field_catalog`: from `project_issue_fields`, two issue types are merged and values united; frequent ids are excluded; when `project_issue_types` raises, the `createmeta` fallback is used.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** Implement. `api.py` still imports the removed names, so pytest of `test_api` stays red until Task 4. Run only `tests/test_jira_client.py`.
- [ ] **Step 4:** `python -m pytest tests/test_jira_client.py -q` passes.
- [ ] **Step 5:** Commit `feat(jira): sibling subtasks and field catalog`. Old names (`DEFAULT_RULES`, `resolve_target`, `default_rules`, `target_status_for`, `QA_STATUSES`) stay until Task 4/5 remove their last use; `should_assign` gets `qa_statuses` as a keyword with the old tuple as default so every commit stays green. Task 5 deletes the old names and their tests.

### Task 3: `core/config.py`

- [ ] **Step 1: Failing tests** in `tests/test_config.py`:
  - a missing file → `cfg.rules == rules.default_ruleset()` and `cfg.jira_fields == {}`;
  - a valid custom ruleset in the file → loaded as is;
  - garbage → default;
  - `jira_fields` that is not a dict → `{}`;
  - env vars never feed these fields.
- [ ] **Step 2–4:** Implement `rules: dict = field(default_factory=rules.default_ruleset)`, `jira_fields: dict`; set in `load_config`.
- [ ] **Step 5:** Commit `feat(config): rules and jira field cache in settings.json`.

### Task 4: `app/api.py`

**Behavior**

- `_fetch_tickets`:
  - `self._siblings = {}` (reset), `raws = [i.raw for i in issues]`;
  - if `rules.needs_siblings(cfg.rules)`, then `self._siblings = jira_client.load_siblings(self._jira, raws, self._log)`;
  - per issue `self._resolve(cfg.rules, matrix, issue)` returns `(target, rule, reason)`; `reason = "rule_keep"` when `target is None`, else `skip_reason(...)`;
  - rows keep all current keys; `rule` is the rule name or `"по умолчанию"`;
  - `qa_statuses = cfg.rules["qa_statuses"]`;
  - afterwards `self._maybe_refresh_fields(cfg, issues)` refreshes the cache when it is empty or does not cover the search's projects (errors are only logged).
- `_process` / `execute` / `retry_ticket`: `should_assign(type, effective, cfg.rules["qa_statuses"])`.
- `get_rules()` → `{"ruleset", "defaults", "statuses", "catalog", "fields_fetched_at", "has_search"}`. `catalog = base_catalog(matrix) + cached fields` (minus ids already present).
- `save_rules(ruleset)` (guarded):
  - `errors = rules.validate(ruleset, statuses)` → `{"ok": False, "errors"}`;
  - else `update_settings({"rules": ruleset})`;
  - if `self._issues`: load missing siblings when needed, recompute `_targets`, return `{"ok": True, "tickets": [{"key", "target", "rule", "skip_reason"}]}`;
  - otherwise `{"ok": True, "tickets": []}`.
- `preview_rules(ruleset)` (guarded):
  - validation errors → `{"errors"}`;
  - no search → `{"rows": []}`;
  - else `{"rows": [{"key", "type", "components", "order", "rule", "target", "skip_reason"}]}`;
  - `order` is `"1 из 2"`-style text for subtasks with known siblings, else `""`;
  - siblings are loaded lazily into `self._siblings` (cache kept until the next search).
- `refresh_jira_fields()` (guarded):
  - no search → `{"error": "no_search"}`;
  - else `field_catalog` → `update_settings({"jira_fields": {"fetched_at", "projects", "fields"}})` → `{"ok": True, "catalog", "fields_fetched_at"}`;
  - a JIRA error → `{"error": "jira", "detail"}`.
- `export_rules(ruleset)`:
  - `self._window.create_file_dialog(webview.SAVE_DIALOG, save_filename="release-notify-rules.json", file_types=("JSON (*.json)",))`;
  - cancel → `{"ok": False, "cancelled": True}`;
  - write `{"app": "release-notify", **ruleset}` (UTF-8, indent 2) → `{"ok": True, "path"}`.
- `import_rules()`:
  - `OPEN_DIALOG` with the same `file_types`;
  - cancel → `{"cancelled": True}`;
  - read; a bad JSON or validation errors → `{"error": text}`;
  - else `{"ruleset": data without "app"}`.
  - The dialog may return a str or a sequence; take the first element.

- [ ] **Step 1: Failing tests** in `tests/test_api.py`:
  - existing fetch test: `rule == "по умолчанию"`, `qa_statuses` from `cfg.rules`; the `cfg` fixture gets `rules=default_ruleset()` and `jira_fields={}`; `field_catalog` is monkeypatched to avoid JIRA;
  - fetch with the default rules and two BE subtasks of one parent: siblings come from a monkeypatched `load_siblings`; the second subtask gets `Testing` with rule «Лишние BE/FE-сабтаски», the first `Closed`;
  - rule with `target None` → `skip_reason == "rule_keep"`, `_targets[key] == (None, "rule_keep")`;
  - `get_rules` shape; `has_search` toggles after a fetch;
  - `save_rules`: invalid → errors and no write; valid → write plus recomputed tickets after a fetch;
  - `preview_rules`: rows and the `order` text; siblings are loaded once (the counter on the fake `load_siblings` stays at 1 over two previews);
  - `refresh_jira_fields`: `no_search`; a success writes `jira_fields`;
  - `export_rules` / `import_rules` with a fake `_window`: cancel; write and read round-trip; invalid file;
  - `execute` assigns only for `cfg.rules["qa_statuses"]`.
- [ ] **Step 2–4:** Implement; the full `python -m pytest -q` passes.
- [ ] **Step 5:** Commit `feat(api): rules-driven targets, rules endpoints, import/export`.

### Task 5: CLI

- [ ] `release_notify.py`:
  - after `find_issues`: `siblings = jira_client.load_siblings(jira, raws, print) if rules.needs_siblings(cfg.rules) else {}`;
  - target `rules.resolve(cfg.rules, issue.raw, siblings.get(rules.parent_key(issue.raw))).target`;
  - `None` → print `"<key>: статус не меняется (правило)"` and skip;
  - else `change_issue_status`.
- [ ] Test `tests/test_cli.py`: monkeypatch `load_config`, `jira_client.connect`, `find_issues`, `load_siblings`, `change_issue_status`, `change_assignee`, `send_telegram`, then run `main()` with argv. Statuses requested: Bug → `DEV Ready For Testing`; a rule with target `None` → not called.
- [ ] Commit `feat(cli): use configurable rules`.

### Task 6: `js/rules-model.js`

**Exports**

- `OPS` — labels and symbols:
  - `in` → `входит в` / `∈`;
  - `not_in` → `не входит` / `∉`;
  - `empty` → `пусто`;
  - `not_empty` → `не пусто`;
  - `contains` → `содержит`;
  - `is` → `=`.
- `opsFor(kind)` — `list` → `[in, not_in, empty, not_empty]`; `text` → `[contains, empty, not_empty]`; `computed` → `[is]`.
- `needsValues(op)`.
- `ORDER_VALUES` — `{first: 'первая', not_first: 'не первая'}`.
- `condParts(cond)` → `{label, sym, values}`, where `values` is the display string (order values translated); `empty` / `not_empty` have no values.
- `newRule()` → `{name: 'Новое правило', enabled: true, conditions: [], target: 'Testing'}`.
- `newCondition(field)`:
  - op: `is` for computed, `contains` for text, `in` for list;
  - values: `['not_first']` for `@subtask_order`, `[]` otherwise;
  - label from `field.name`.
- `move(arr, from, to)` returns a new array.
- `clone`, `same(a, b)` (JSON compare).
- `targetText(t)` → `t ?? 'Не менять'`.

- [ ] Tests `rules-model.test.js` for each export; `condParts` for `in` with two values, `empty`, `@subtask_order not_first`.
- [ ] Commit `feat(web): rules model helpers`.

### Task 7: `js/rule-popover.js`

**Exports**

- `openList(anchor, {title, options: [{value, label, sel}], onPick})`.
- `openFieldPicker(anchor, {catalog, onPick})`:
  - search input filters by name, case-insensitively;
  - groups in order `frequent`, `computed`, `project` with captions «частые», «вычисляемые», «все поля проекта»;
  - `unsupported` → `.dis` with «позже», not clickable.
- `openCondition(anchor, {cond, field, onApply, onDelete, onChangeField})`:
  - op segment from `opsFor(field.kind)`;
  - values: a checkbox list with search when `field.values` is an array; a chip input (Enter or comma) when `null`; a text input for `contains`; a radio for `@subtask_order`;
  - «Готово» → `onApply(newCond)`; «Удалить условие» → `onDelete()`.
- `closeRulePopover()`.

One `#rule-popover` element in `document.body`. It is positioned under the anchor and flips above near the bottom (same math as `status-picker.js`), closes on Esc, outside click and scroll.

- [ ] Tests:
  - `openList` picks a value;
  - the field picker filters and ignores unsupported fields;
  - the condition popover: toggling checkboxes plus «Готово» gives a cond with these values;
  - switching op to `empty` hides the values;
  - the chip input adds on Enter;
  - Esc closes.
- [ ] Commit `feat(web): rule editor popovers`.

### Task 8: Screen 02 — `js/rules.js`, markup, styles

**Markup**

`#screen-rules` contains:

- the page header (kicker «Правила / конструктор»);
- `#rules-banner`;
- a toolbar: `#rules-fields-info`, buttons `#btn-fields-refresh`, `#btn-rules-import`, `#btn-rules-export`;
- `#rules-list`;
- `#btn-rule-add`;
- the panel `#rules-preview`;
- the panel «Переназначение на QA» with `#rules-qa`;
- the save bar `[data-action=rules-reset]`, `[data-action=rules-cancel]`, `[data-action=rules-save]`.

**Controller**

- `init({ onSaved })` loads `get_rules` into the module state: `data`, `saved = clone(ruleset)`, `draft = clone(ruleset)`.
- `render()` draws:
  - the cards: handle, number, a name `<input class="rule-name">`, `.mk-switch`-like toggle (`.sw`), delete;
  - the condition chips (`.cond`, `data-i`), «+ условие», «→», a status button;
  - a warning `.hint.warn` «без условий — сработает для всех» when a rule has no conditions;
  - the «иначе» card;
  - the QA chips;
  - the nav dirty dot (`.nav-item[data-screen=rules]`).
- Every draft change → `changed()` → `render()` + `schedulePreview()` (300 ms debounce, `preview_rules(draft)`; `{errors}` → banner; `rows` → table; no search → hint).
- Reorder:
  - HTML5 drag-and-drop on cards (`draggable` set on the handle `pointerdown`); `drop` → `move`;
  - plus keyboard: `Alt+↑ / Alt+↓` on a focused card.
- Save:
  - `save_rules(draft)`; `ok` → `saved = clone(draft)`, `onSaved(tickets)`, banner cleared;
  - errors → banner with the joined errors;
  - `{error:'busy'}` → banner «Дождись окончания выполнения».
- Cancel → `draft = clone(saved)`. Reset → `draft = clone(data.defaults)`.
- «+ добавить правило»: inserts `newRule()` at the end of `draft.rules` (before «иначе») and opens the field picker anchored at the new card's «+ условие».
- Validation errors from `save_rules` / `preview_rules` are strings prefixed with «Правило N:»; the banner lists them (no per-card highlight in v1).
- Refresh fields: `refresh_jira_fields()`; `no_search` → banner «Сначала найди тикеты на экране «Запуск»»; ok → catalog and info updated.
- Export: `export_rules(draft)`. Import: `import_rules()` → `ruleset` replaces `draft` (dirty); `error` → banner.

- [ ] Tests (rewrite `rules.test.js`; `test-setup.js` gets the new API methods and the new `get_rules` mock shape):
  - renders cards from the mock (names, chip text «Тип ∈ Sub-task»), the else card and the QA chips;
  - toggle, rename, delete and add rule change dirty and enable cancel;
  - editing a condition through the popover updates the chip;
  - reorder via `Alt+↓`;
  - save with errors shows the banner; save ok calls `onSaved` with tickets and clears dirty;
  - preview debounce (fake timers): one `preview_rules` call after several edits, rows rendered;
  - import replaces the draft; reset restores the defaults.
- [ ] Commit `feat(web): rules constructor screen`.

### Task 9: Run screen integration

- [ ] `run.js`:
  - `SKIP_TEXT.rule_keep = (t) => t.rule === 'по умолчанию' ? 'по умолчанию: не менять' : \`правило «${t.rule}»: не менять\``;
  - `export function applyRetarget(rows)`: only in phase `review`/`stale`; for each row with a known key it sets `t.target`, `t.rule`, `t.skipReason = row.skip_reason || null`, then normalizes the override via `setOverride(t, t.override)`; finally `render()`.
- [ ] `main.js`: `rules.init({ onSaved: run.applyRetarget })`.
- [ ] Tests in `run.test.js`:
  - `rule_keep` text;
  - `applyRetarget` updates the target and keeps a manual override;
  - nothing changes in phase `done`.
- [ ] Commit `feat(web): run screen follows saved rules`.

### Task 10: Docs and verification

- [ ] `CLAUDE.md`: `core/rules.py`, the new jira_client functions, config fields, API methods, frontend modules; remove the mentions of `DEFAULT_RULES`, `resolve_target` and the read-only screen 02.
- [ ] `README.md`: one paragraph about screen 02.
- [ ] Full suites: `python -m pytest -q`, `npx vitest run`.
- [ ] Real window (driver script, read-only search over the user's tickets):
  - screen 02 renders the default rules;
  - the preview shows per-ticket rules;
  - adding a condition through the popover works;
  - no transitions are executed.
- [ ] Commit `docs: rules constructor`.
