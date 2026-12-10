# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Language

Communicate with the user in Russian.

## Setup

```bash
pip install -r requirements-dev.txt
```

## Running

UI (desktop app, pywebview):
```bash
python -m app.main
```

CLI:
```bash
python release_notify.py <environment> <release> <rc> <commit1> [commit2 ...]
```

Example:
```bash
python release_notify.py QA 26.1.0 7 \
  "abc12345(BugFix DEV-12345 Fix something)" \
  "def67890(BugFix DEV-67890 Fix something else)"
```

Or pull commits from GitLab by tag instead of passing them (requires `GITLAB_HOST`/`GITLAB_TOKEN`/`GITLAB_PROJECT`); commits are taken between the given tag and the previous one:
```bash
python release_notify.py QA 26.1.0 7 --tag 26.1.0-rc7
```

Tests:
```bash
python -m pytest
```

Frontend tests (requires `npm ci`):
```bash
npx vitest run
```

Build via PyInstaller (`dist/ReleaseNotify.exe` on Windows, `dist/ReleaseNotify.app` on macOS; no cross-compilation — build on the target OS):
```bash
python -m PyInstaller build.spec --noconfirm
```

The app icon comes from `assets/icon/icon.ico` (Windows) / `assets/icon/icon.icns` (macOS), generated from `assets/icon/icon.svg` (master) and `assets/icon/icon-small.svg` (16–32 px) by `python tools/make_icons.py` (needs `pip install playwright && playwright install chromium`; generated files, including `app/web/assets/favicon.ico`, are committed, so CI doesn't need a browser). If an old `dist/ReleaseNotify.exe` is pinned to the taskbar, Windows may keep showing its cached icon — re-pin it.

CI (`.github/workflows/build.yml`) runs tests and builds Windows + macOS (arm64, Intel) on every push to `main`; pushing a `v*` tag publishes the builds to GitHub Releases. macOS `.app` is unsigned — first launch requires right-click → Open (Gatekeeper).

## Architecture

`core/` — framework-agnostic logic shared by the UI and the CLI:

- `config.py` — `Config` dataclass + `load_config()`/`save_config()`. Settings resolve from `%APPDATA%\release-notify\settings.json` (or `~/.config/release-notify/settings.json` if `APPDATA` unset) first; any field missing there falls back to environment variables / `.env` (loaded via `python-dotenv`). `settings_path()` uses `APP_NAME = "release-notify"`. `theme` (Windows XP colour scheme `blue|olive|silver`; legacy `light|dark|system` and anything else read as `blue`), `last_input_mode` (`manual|gitlab`) and `ticket_columns` (fractions of the ticket list columns `key/task/flow/why`, normalized to sum 1 by `ticket_columns()`; `{}` if invalid) are read only from `settings.json` (no env fallback); so are `rules` (the rules constructor ruleset, via `rules.load()` — invalid or missing → `rules.default_ruleset()`) and `jira_fields` (cached JIRA field catalog `{fetched_at, projects, fields}`). `update_settings(patch)` rewrites only the given keys under a lock and never copies env values into the file. `_write_json` writes atomically (temp file + `os.replace`).
- `rules.py` — rules constructor, pure (works on `issue.raw` dicts). A ruleset is `{version, rules: [{name, enabled, conditions: [{field, label, op, values}], target}], default, qa_statuses}`; `target`/`default` `None` = «Не менять». `resolve()` returns the first enabled rule whose conditions all match (`Resolution(target, rule)`; no match → `default` with rule `по умолчанию`). Operators `in`/`not_in`/`empty`/`not_empty`/`contains` compare case-insensitively on values normalized by `field_values()` (dict → `name`/`value`/`key`); computed `@summary_prefix` (`summary_prefix()`: first word of the summary, upper-cased — `BE - …`/`[fe] …`/`AN РП - …` → BE/FE/AN; list operators, values typed by hand) and `@subtask_order` (`is first|not_first`) uses `subtask_position()` among the parent's subtasks with the same summary prefix, ordered by `created` then key number (not by component: `Talys.SDE.BackEnd` is also set on AN/QA subtasks). `validate()` returns messages prefixed «Правило N:»; `default_ruleset()` = «Лишние BE/FE-сабтаски» (Sub-task, prefix BE/FE, not first → Testing), «Сабтаски» → Closed, «Баги» → DEV Ready For Testing, otherwise Testing.
- `tickets.py` — `extract_jira_tickets()` extracts Jira ticket IDs (e.g. `DEV-12345`) from commit strings via regex `[A-Z]+-\d+`, de-duplicated in order of appearance.
- `jira_client.py` — JIRA API access via `python-jira`. `connect()` opens a session; `find_issues()` fetches issues and collects per-ticket errors; `load_workflow_matrix()` reads `core/workflow_matrix.json` (via `resource_path()`, so it works both from source and from the PyInstaller bundle); `find_path_to_target()` does BFS over the matrix to find the transition path from an issue's current status to its target status; `transition_to()` walks that path calling `jira.transition_issue()` (`change_issue_status()` is the CLI bool wrapper); `statuses_for()` lists every status of an issue type with BFS step count/path (`None` if unreachable); `skip_reason()` returns `already`/`no_path`/`unknown_type`/`unknown_status`/`None`. `transition_to()`/`assign_qa()` return `TransitionResult`/`AssignResult` with error text; `change_issue_status()`/`change_assignee()` are bool wrappers used by the CLI. `should_assign(target, qa_statuses)` — reassign to QA any ticket (Sub-tasks included) whose final status is in the ruleset's `qa_statuses`; rules constructor data: `all_statuses()` (union over the matrix), `subtask_siblings()` (`[{key, created, summary}]` via JQL `parent = K ORDER BY created ASC, key ASC`, paginated) and `load_siblings()` (per distinct parent of subtasks; JIRA error → `None`), `field_kind()`, `base_catalog()` (frequent fields + computed `@summary_prefix` and `@subtask_order`, available without JIRA), `field_catalog()` (createmeta per project/issue type, legacy `createmeta(expand=…)` fallback) and `merge_catalog()` (fills frequent fields' values from the cache); `pick_assignee()`/`change_assignee()` assign to the reporter if they're a QA tester, otherwise to the QA lead.
- `telegram.py` — `build_message()` builds the HTML-formatted Telegram message (environment/release/rc and summaries are HTML-escaped); `send_telegram()` posts it via the Bot API, with optional SOCKS5/HTTP proxy support (`cfg.telegram_proxy`, requires `requests[socks]`).
- `gitlab_client.py` — GitLab REST API access (optional feature). `list_tags()` fetches all project tags (paginated); `previous_tag()` parses tags of the form `X.Y.Z-rcN` (optional `v` prefix; alphanumeric components allowed — numeric < alphabetic, alphabetic compared lexicographically) into a comparable tuple, sorts, and returns the closest tag smaller than a target (`ValueError` if the target is unknown or has no predecessor); `compare()` returns the commit titles between two refs via the compare API; `commits_for_tag()` orchestrates `list_tags → previous_tag → compare`, returning `(from_tag, to_tag, commit_titles)`. The titles feed the same `extract_jira_tickets()` used by the manual paste path.
- `ui_theme.py` — `window_background(theme)`: the XP dialog face colour of the scheme (`#ECE9D8`, silver `#E0DFE3`; unknown → blue) for the pywebview window background before the page loads, so there is no white flash. The window has no system frame, so nothing paints a native title bar.
- `resources.py` — `resource_path()` resolves a relative path against `sys._MEIPASS` when frozen by PyInstaller, or against the repo root when running from source.

`app/` — desktop UI:

- `main.py` — creates the pywebview window (`app/web/index.html`) with `js_api=Api()`. pywebview picks the backend per platform (EdgeChromium/WebView2 on Windows, Cocoa/WebKit on macOS); `build.spec` lists the matching backend in `hiddenimports` since PyInstaller can't see that dynamic import. The window is frameless (`frameless=True`, `easy_drag=False`, `min_size=api.MIN_SIZE`): the page draws the XP title bar, dragging works through the `.pywebview-drag-region` class on `#titlebar` only. On Windows a frameless WinForms window has no system resize handles, so the size grip in the status bar resizes it via `Api.window_resize`; macOS loses its traffic lights and uses the same XP caption buttons. `window.events.maximized/restored` are wired to `Api._on_maximized/_on_restored`, which keep `_maximized` in sync and call `windowState(bool)` in the page (Win+↑, taskbar). When running from source on Windows (`FROM_SOURCE_ON_WINDOWS`), `main()` sets its own AppUserModelID (`ReleaseNotify.dev`; otherwise the taskbar groups the window with `python.exe` and shows the Python icon) and a `before_show` hook sets the window icon from `assets/icon/icon.ico`; the frozen `.exe` already carries its icon and keeps the default AppUserModelID so pinned shortcuts still group.
- `api.py` — `Api` js_api bridge: `get_settings`, `save_settings` (writes only connection/team fields via `update_settings`), `set_ui_prefs` (`theme`, `last_input_mode`, `ticket_columns`; non-dict input is ignored), `window_minimize`/`window_toggle_maximize` (→ `{maximized}`; the wanted state is stored before calling `maximize()`/`restore()` because the window event may fire inside the call)/`window_close`/`window_size`/`window_resize(w, h)` (clamped to `MIN_SIZE`) for the self-drawn frame, `get_rules` (`ruleset`, `defaults`, `statuses`, `catalog`, `fields_fetched_at`, `has_search`), `save_rules(ruleset)` (validates, writes `rules`, re-targets the last search and returns `tickets`), `preview_rules(ruleset)` (rows for the last search without saving; sibling subtasks are loaded lazily and cached until the next search), `refresh_jira_fields()` (`no_search` without a search), `export_rules(ruleset)`/`import_rules()` (pywebview file dialogs), `test_telegram`/`test_jira`/`test_gitlab`, `get_gitlab_tags`, `parse_and_fetch`/`fetch_from_gitlab` (share `_fetch_tickets`, which resolves targets via `cfg.rules` — `skip_reason` `rule_keep` when a rule says «Не менять» — refreshes the field cache when it lacks the search's projects, and adds `target`, `rule` (rule name or `по умолчанию`), `skip_reason`, `statuses`, `assignee`, `components` per ticket and `qa_statuses`, `commit_count`, `browse_url` = `https://<jira_host>/browse/`), `execute(keys, env, release, rc, overrides)` (`overrides` = `{key: status|None}` for manual choices only; `None` = leave status and assignee; a ticket already in its target status (`skip_reason` `already`) keeps the target, so it gets no transitions but is still reassigned if that status is a QA status), `retry_ticket(key, target)`, `resend_telegram`. Progress is pushed to JS via `evaluate_js` (`appendLog`, `ticketProgress`, `telegramProgress`); these `_js` callbacks are best-effort — an `evaluate_js` failure is logged to stderr and never aborts `execute`. A `_busy` guard rejects parallel `parse_and_fetch`/`fetch_from_gitlab`/`execute`/`retry_ticket`/`resend_telegram` with `{"error": "busy"}` — every js_api call runs in its own thread. **Important:** the window reference is stored as `self._window` (leading underscore) and assigned *after* `create_window()` in `main.py`. pywebview reflects only public (non-underscore) attributes of the js_api object to build the JS bridge — a public `window`/similar attribute here would break that reflection and expose/shadow unintended methods to the frontend. Keep any non-API internal state on underscore-prefixed attributes.
- `web/` — Windows XP «Explorer» layout in vanilla ES modules, no build step: XP title bar (`#titlebar`, caption buttons) → toolbar with one `.tool-set[data-for]` per screen (the screen's default button on the right) → read-only address bar → blue task pane (`#task-actions` «Задачи», «Разделы» nav with the five screens Запуск / Правила — rules constructor / Подключения / Команда QA / Оформление, `#task-details` «Подробно») next to the white screen area → status bar (`#status-text`, `#status-prog` segmented progress, `#side-conn-*` connection cells, `#size-grip`). `js/main.js` (boot via inline module in `index.html`, routing — `showScreen` toggles screens, toolbar sets, caption/address via `js/window.js`, static tasks and hints via `js/panes.js`, recomputes the rules preview through `rules.onShow()` —, global Python callbacks; `openExternalLinks` opens `http(s)` links without `target` via `window.open` so they go to the system browser instead of navigating the app window), `js/run.js` (run screen; phases `input → review ⇄ stale → running → done`; inputs and the mode segment are locked while a search is in flight; per-ticket status popover from `js/status-picker.js` — flips above its anchor near the viewport bottom, closes on scroll/Esc/outside click; a plain click selects one row like Explorer, Ctrl/Shift multi-select; bulk «Перевести в… / Не менять статус / Сбросить к правилам» are toolbar buttons enabled while something is selected; `renderChrome()` fills the task pane (phase-dependent tasks, details of the single selected ticket — reason, transition path, assignee), the status bar and the address — only while the run screen is visible; the assignee column shows the QA login (`.who`); ticket keys link to `browse_url + key` with `target=_blank`, which pywebview opens in the system browser), `js/columns.js` (ticket list columns: header with resize handles on every inner border, dragging moves width between the two neighbours only, widths are `fr` fractions persisted via `set_ui_prefs({ticket_columns})`, double-click restores defaults; checkbox and the 128px assignee column are fixed), `js/settings.js` (03+04 share one form; QA testers and the QA lead are list rows with a remove button — the lead input is shown only while no lead is set; connection states `off/unknown/ok/error`, no auto-check because `test_telegram` posts a real message; «Отменить» also resets connection checks of reverted services; a save failure shows a banner), `js/theme.js` (XP scheme `blue|olive|silver` as `data-theme` on `<html>`, unknown → `blue`), `js/window.js` (caption buttons, double-click maximize, size grip with `requestAnimationFrame`-throttled `window_resize`, `setTitle`/`setAddress`, global `windowState`), `js/panes.js` (`setTasks`/`setDetails`/`setStatus`/`setProgress`), `js/state.js`, `js/api.js` (only place touching `pywebview.api`), `js/util.js`, `js/modal.js`, `js/rules.js` (screen 02: rule cards with name/«Включено» check box/drag-and-drop or Alt+↑/↓, condition chips, status pickers, QA statuses, debounced `preview_rules`, save/cancel/reset, field refresh, import/export; `onSaved` → `run.applyRetarget`), `js/rules-model.js` (pure helpers: operators per field kind, chip text, new rule/condition, reorder), `js/rule-popover.js` (field picker, condition editor, option list; one `#rule-popover`). Styles: `styles/tokens.css` (XP colours as CSS variables per scheme), `styles/base.css` (window chrome, XP controls, menus, dialog, scrollbars, icons as SVG data URIs), `styles/screens.css`. `base.css` has `[hidden] { display: none !important }`, so the `hidden` attribute works on `.screen` sections and elements with `display: flex`. `html.booting` hides the body until the theme is applied (no `localStorage`: pywebview runs in private mode). Modules have no import-time side effects; tests live in `web/__tests__/` (vitest + jsdom, setup in repo-root `test-setup.js` with a `pywebview.api` mock).

`release_notify.py` — thin CLI: parses args with `argparse`, loads config via `core.config.load_config()`, then calls the same `core` functions the UI uses (extract tickets → fetch issues → change status → change assignee → build & send Telegram message). The CLI resolves targets with the same `cfg.rules` (`rules.resolve`, siblings loaded only when a rule uses subtask order; «Не менять» → skipped), uses the bool wrappers (`change_issue_status()`/`change_assignee()`) and, like the UI, reassigns a ticket (Sub-tasks included) only after a successful move into — or when it is already in — one of the ruleset's `qa_statuses`; «Не менять» and failed moves leave the assignee. Accepts either positional commit strings or `--tag <release-tag>` to pull commits from GitLab.

`tests/` — pytest suite covering `core/rules.py` (`test_rules.py`), `release_notify.py` (`test_cli.py`), `core/config.py`, `core/gitlab_client.py`, `core/jira_client.py`, `core/telegram.py`, `core/tickets.py`, `core/ui_theme.py` (`test_ui_theme.py`), `app/api.py` (`test_api.py`), and `tools/make_icons.py` plus the committed icons and their use in `build.spec` (`test_icons.py`). Frontend: vitest suite in `app/web/__tests__/`.

## Environment variables

Only used as a fallback when a field is missing from `%APPDATA%\release-notify\settings.json` (see `core/config.py`); normally configured through the app's Settings screen instead.

| Variable | Required | Description |
|---|---|---|
| `BOT_TOKEN` | yes | Telegram bot token |
| `CHAT_ID` | yes | Target Telegram chat/group ID |
| `JIRA_HOST` | yes | Jira hostname, e.g. `jira.yourcompany.com` |
| `JIRA_USERNAME` | yes | Jira API username |
| `JIRA_PASSWORD` | yes | Jira API password |
| `JIRA_QA_TESTERS` | no | Comma-separated Jira usernames of QA testers |
| `JIRA_QA_LEAD` | no | Jira username of the QA lead (fallback assignee) |
| `TELEGRAM_PROXY` | no | Proxy for Telegram API, e.g. `socks5://user:pass@host:port` |
| `GITLAB_HOST` | no | GitLab hostname, e.g. `gitlab.yourcompany.com` (enables the tag mode) |
| `GITLAB_TOKEN` | no | GitLab access token (`PRIVATE-TOKEN`) |
| `GITLAB_PROJECT` | no | GitLab project path or numeric id, e.g. `group/repo` |
