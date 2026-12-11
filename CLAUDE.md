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

CI (`.github/workflows/build.yml`) runs tests and builds Windows + macOS (arm64, Intel) on every push to `main`; pushing a `v*` tag first writes the tag into `core/version.py` (`VERSION = "v1.2.0"`; untagged builds stay `dev`) and publishes the builds to GitHub Releases, which is where the in-app updater looks. macOS `.app` is unsigned — first launch requires right-click → Open (Gatekeeper).

## Architecture

`core/` — framework-agnostic logic shared by the UI and the CLI:

- `config.py` — `Config` dataclass + `load_config()`/`save_config()`. Settings resolve from `%APPDATA%\release-notify\settings.json` (or `~/.config/release-notify/settings.json` if `APPDATA` unset) first; any field missing there falls back to environment variables / `.env` (loaded via `python-dotenv`). `settings_path()` uses `APP_NAME = "release-notify"`. `theme` (`light|dark|system`), `last_input_mode` (`manual|gitlab`) and `ticket_columns` (fractions of the ticket list columns `key/task/flow/why`, normalized to sum 1 by `ticket_columns()`; `{}` if invalid) are read only from `settings.json` (no env fallback); so are `rules` (the rules constructor ruleset, via `rules.load()` — invalid or missing → `rules.default_ruleset()`) and `jira_fields` (cached JIRA field catalog `{fetched_at, projects, fields}`). `update_settings(patch)` rewrites only the given keys under a lock and never copies env values into the file. `_write_json` writes atomically (temp file + `os.replace`).
- `rules.py` — rules constructor, pure (works on `issue.raw` dicts). A ruleset is `{version, rules: [{name, enabled, conditions: [{field, label, op, values}], target}], default, qa_statuses}`; `target`/`default` `None` = «Не менять». `resolve()` returns the first enabled rule whose conditions all match (`Resolution(target, rule)`; no match → `default` with rule `по умолчанию`). Operators `in`/`not_in`/`empty`/`not_empty`/`contains` compare case-insensitively on values normalized by `field_values()` (dict → `name`/`value`/`key`); computed `@summary_prefix` (`summary_prefix()`: first word of the summary, upper-cased — `BE - …`/`[fe] …`/`AN РП - …` → BE/FE/AN; list operators, values typed by hand), `@parent_type` (issue type of the parent from `fields.parent.fields.issuetype`, which JIRA includes in a subtask's `parent`; empty for non-subtasks) and `@subtask_order` (`is first|not_first`) uses `subtask_position()` among the parent's subtasks with the same summary prefix, ordered by `created` then key number (not by component: `Talys.SDE.BackEnd` is also set on AN/QA subtasks). `validate()` returns messages prefixed «Правило N:»; `default_ruleset()` = «Сабтаски багов» (Sub-task, parent type Bug → Testing: the Sub-task workflow has no DEV Ready For Testing), «Лишние BE/FE-сабтаски» (Sub-task, prefix BE/FE, not first → Testing), «Сабтаски» → Closed, «Баги» → DEV Ready For Testing, otherwise Testing.
- `tickets.py` — `extract_jira_tickets()` extracts Jira ticket IDs (e.g. `DEV-12345`) from commit strings via regex `[A-Z]+-\d+`, de-duplicated in order of appearance.
- `jira_client.py` — JIRA API access via `python-jira`. `connect()` opens a session; `find_issues()` fetches issues and collects per-ticket errors; `load_workflow_matrix()` reads `core/workflow_matrix.json` (via `resource_path()`, so it works both from source and from the PyInstaller bundle); `find_path_to_target()` does BFS over the matrix to find the transition path from an issue's current status to its target status; `transition_to()` walks that path calling `jira.transition_issue()` (`change_issue_status()` is the CLI bool wrapper); `statuses_for()` lists every status of an issue type with BFS step count/path (`None` if unreachable); `skip_reason()` returns `already`/`no_path`/`unknown_type`/`unknown_status`/`None`. `transition_to()`/`assign_qa()` return `TransitionResult`/`AssignResult` with error text; `change_issue_status()`/`change_assignee()` are bool wrappers used by the CLI. `should_assign(target, qa_statuses)` — reassign to QA any ticket (Sub-tasks included) whose final status is in the ruleset's `qa_statuses`; rules constructor data: `all_statuses()` (union over the matrix), `subtask_siblings()` (`[{key, created, summary}]` via JQL `parent = K ORDER BY created ASC, key ASC`, paginated) and `load_siblings()` (per distinct parent of subtasks; JIRA error → `None`), `field_kind()`, `base_catalog()` (frequent fields + computed `@summary_prefix`, `@parent_type` (values = matrix issue types) and `@subtask_order`, available without JIRA), `field_catalog()` (createmeta per project/issue type, legacy `createmeta(expand=…)` fallback) and `merge_catalog()` (fills frequent fields' values from the cache; `@parent_type` takes the cached `issuetype` values — all project types, e.g. New Feature/Epic); `pick_assignee()`/`change_assignee()` assign to the reporter if they're a QA tester, otherwise to the QA lead.
- `telegram.py` — `build_message()` builds the HTML-formatted Telegram message (environment/release/rc and summaries are HTML-escaped); `send_telegram()` posts it via the Bot API, with optional SOCKS5/HTTP proxy support (`cfg.telegram_proxy`, requires `requests[socks]`).
- `gitlab_client.py` — GitLab REST API access (optional feature). `list_tags()` fetches all project tags (paginated); `previous_tag()` parses tags of the form `X.Y.Z-rcN` (optional `v` prefix; alphanumeric components allowed — numeric < alphabetic, alphabetic compared lexicographically) into a comparable tuple, sorts, and returns the closest tag smaller than a target (`ValueError` if the target is unknown or has no predecessor); `compare()` returns the commit titles between two refs via the compare API; `commits_for_tag()` orchestrates `list_tags → previous_tag → compare`, returning `(from_tag, to_tag, commit_titles)`. The titles feed the same `extract_jira_tickets()` used by the manual paste path.
- `ui_theme.py` — `system_prefers_dark()` (Windows registry / macOS `defaults`, `False` on error), `is_dark(theme)`, `window_background(theme)` for the pywebview window background before the page loads, and `apply_titlebar(hwnd, dark)` — paints the native Windows title bar via `DwmSetWindowAttribute` (immersive dark mode, Win10 20H1+; caption/text colour, Win11). No-op (`False`) off Windows, without an `hwnd` or on error.
- `version.py` — `VERSION = "dev"`; only CI overwrites it on tag builds, never commit a release value.
- `updater.py` — self-update from GitHub Releases of `petr-ananev/telegram-release-notify` (public, no token), no UI knowledge. `latest_release()` (`/releases/latest` → `Release(tag, url, assets)`), `parse_version()`/`is_newer()` (`vX.Y.Z` only; unparsable — e.g. `dev` — is never newer), `pick_asset()` (`ReleaseNotify-windows.exe` / `-macos-arm64.zip` / `-macos-intel.zip` by `platform`), `install_target()` → `(path, None)` or `(None, reason)` with reason `source`/`not_bundle`/`translocated` (macOS AppTranslocation)/`readonly`/`unsupported`, `download()` (streamed, size-checked, removed on failure), `apply_windows()` (a running exe can be renamed but not overwritten: `exe → exe.old`, new file in place, rollback on failure; the file name is kept so pinned shortcuts work), `apply_macos()` (`ditto -x -k` into `.ReleaseNotify-update/` next to the bundle, quarantine removed, bundle swapped, rollback), `install()` (all of it; `UpdateError(reason)`), `restart()` (Windows: new process with `PYINSTALLER_RESET_ENVIRONMENT=1`, otherwise the onefile bootloader reuses the old process's `_MEI` dir; macOS: `open -n`), `cleanup()` (removes `exe.old`/`exe.download`/staging dir of a frozen build, errors ignored).
- `resources.py` — `resource_path()` resolves a relative path against `sys._MEIPASS` when frozen by PyInstaller, or against the repo root when running from source.

`app/` — desktop UI:

- `main.py` — creates the pywebview window (`app/web/index.html`) with `js_api=Api()`. pywebview picks the backend per platform (EdgeChromium/WebView2 on Windows, Cocoa/WebKit on macOS); `build.spec` lists the matching backend in `hiddenimports` since PyInstaller can't see that dynamic import. A `before_show` hook (runs synchronously on the UI thread before `Show()`) stores the WinForms HWND in `api._hwnd` and paints the title bar for the saved theme, so there is no white flash; on macOS the title bar stays system-drawn. When running from source on Windows (`FROM_SOURCE_ON_WINDOWS`), `main()` sets its own AppUserModelID (`ReleaseNotify.dev`; otherwise the taskbar groups the window with `python.exe` and shows the Python icon) and the hook sets the window icon from `assets/icon/icon.ico`; the frozen `.exe` already carries its icon and keeps the default AppUserModelID so pinned shortcuts still group. A daemon `threading.Timer(5, updater.cleanup)` removes leftovers of the previous update — delayed because the old process is still exiting and holds `exe.old`; if it fails, the next start retries.
- `api.py` — `Api` js_api bridge: `get_settings` (+ `app_version`), `save_settings` (writes only connection/team fields via `update_settings`), `set_ui_prefs` (`theme`, `last_input_mode`, `ticket_columns`; non-dict input is ignored), `set_window_theme("dark"|"light")` (repaints the native title bar; `js/theme.js` calls it from `applyTheme` with the resolved theme, including OS changes in `system` mode), `get_rules` (`ruleset`, `defaults`, `statuses`, `catalog`, `fields_fetched_at`, `has_search`), `save_rules(ruleset)` (validates, writes `rules`, re-targets the last search and returns `tickets`), `preview_rules(ruleset)` (rows for the last search without saving; sibling subtasks are loaded lazily and cached until the next search), `refresh_jira_fields()` (`no_search` without a search), `export_rules(ruleset)`/`import_rules()` (pywebview file dialogs), `test_telegram`/`test_jira`/`test_gitlab`, `get_gitlab_tags`, `parse_and_fetch`/`fetch_from_gitlab` (share `_fetch_tickets`, which resolves targets via `cfg.rules` — `skip_reason` `rule_keep` when a rule says «Не менять» — refreshes the field cache when it lacks the search's projects, and adds `target`, `rule` (rule name or `по умолчанию`), `skip_reason`, `statuses`, `assignee`, `components` per ticket and `qa_statuses`, `commit_count`, `browse_url` = `https://<jira_host>/browse/`), `execute(keys, env, release, rc, overrides)` (`overrides` = `{key: status|None}` for manual choices only; `None` = leave status and assignee; a ticket already in its target status (`skip_reason` `already`) keeps the target, so it gets no transitions but is still reassigned if that status is a QA status), `retry_ticket(key, target)`, `resend_telegram`, `check_update()` (`{current, latest, newer, dev, url, can_install, reason}` or `{current, error}`; remembers the release in `_release`), `install_update()` (installs, restarts the new instance and closes the window after 0.5 s via `_close_soon`; `{ok: false, reason?, error, url}` on failure). Progress is pushed to JS via `evaluate_js` (`appendLog`, `ticketProgress`, `telegramProgress`, `updateProgress`); these `_js` callbacks are best-effort — an `evaluate_js` failure is logged to stderr and never aborts `execute`. A `_busy` guard rejects parallel `parse_and_fetch`/`fetch_from_gitlab`/`execute`/`retry_ticket`/`resend_telegram`/`install_update` with `{"error": "busy"}` — every js_api call runs in its own thread. **Important:** the window reference is stored as `self._window` (leading underscore) and assigned *after* `create_window()` in `main.py`. pywebview reflects only public (non-underscore) attributes of the js_api object to build the JS bridge — a public `window`/similar attribute here would break that reflection and expose/shadow unintended methods to the frontend. Keep any non-API internal state on underscore-prefixed attributes.
- `web/` — sidebar app (01 Запуск, 02 Правила — rules constructor, 03 Подключения, 04 Команда QA, 05 Оформление) in vanilla ES modules, no build step: `js/main.js` (boot via inline module in `index.html`, routing, global Python callbacks; `openExternalLinks` opens `http(s)` links without `target` via `window.open` so they go to the system browser instead of navigating the app window), `js/run.js` (run screen; phases `input → review ⇄ stale → running → done`; inputs and the mode segment are locked while a search is in flight; per-ticket status popover from `js/status-picker.js` — flips above its anchor near the viewport bottom, closes on scroll/Esc/outside click; Ctrl/Shift multi-select with a bulk bar; ticket keys link to `browse_url + key` with `target=_blank`, which pywebview opens in the system browser), `js/columns.js` (ticket list columns: header with resize handles on every inner border, dragging moves width between the two neighbours only, widths are `fr` fractions persisted via `set_ui_prefs({ticket_columns})`, double-click restores defaults; checkbox and avatar columns are fixed), `js/settings.js` (03+04 share one form; QA testers and the QA lead are chips — the lead input is shown only while no lead is set; connection states `off/unknown/ok/error`, no auto-check because `test_telegram` posts a real message; «Отменить» also resets connection checks of reverted services; a save failure shows a banner), `js/theme.js` (`data-theme` on `<html>`; `system` follows `prefers-color-scheme`), `js/update.js` (`#update` block at the bottom of the sidebar: version, «проверить»; a silent startup check offers «Обновить и перезапустить» only for a newer release — a manual check also offers the latest release to a `dev` build; `can_install: false` → a link to the release with the reason; startup errors are ignored), `js/state.js`, `js/api.js` (only place touching `pywebview.api`), `js/util.js`, `js/modal.js`, `js/rules.js` (screen 02: rule cards with name/switch/drag-and-drop or Alt+↑/↓, condition chips, status pickers, QA statuses, debounced `preview_rules`, save/cancel/reset, field refresh, import/export; `onSaved` → `run.applyRetarget`), `js/rules-model.js` (pure helpers: operators per field kind, chip text, new rule/condition, reorder), `js/rule-popover.js` (field picker, condition editor, option list; one `#rule-popover`). Styles: `styles/tokens.css` (all colours as CSS variables per theme), `styles/base.css`, `styles/screens.css`. `base.css` has `[hidden] { display: none !important }`, so the `hidden` attribute works on `.screen` sections and elements with `display: flex`. `html.booting` hides the body until the theme is applied (no `localStorage`: pywebview runs in private mode). Modules have no import-time side effects; tests live in `web/__tests__/` (vitest + jsdom, setup in repo-root `test-setup.js` with a `pywebview.api` mock and a `matchMedia` stub).

`release_notify.py` — thin CLI: parses args with `argparse`, loads config via `core.config.load_config()`, then calls the same `core` functions the UI uses (extract tickets → fetch issues → change status → change assignee → build & send Telegram message). The CLI resolves targets with the same `cfg.rules` (`rules.resolve`, siblings loaded only when a rule uses subtask order; «Не менять» → skipped), uses the bool wrappers (`change_issue_status()`/`change_assignee()`) and, like the UI, reassigns a ticket (Sub-tasks included) only after a successful move into — or when it is already in — one of the ruleset's `qa_statuses`; «Не менять» and failed moves leave the assignee. Accepts either positional commit strings or `--tag <release-tag>` to pull commits from GitLab.

`tests/` — pytest suite covering `core/rules.py` (`test_rules.py`), `release_notify.py` (`test_cli.py`), `core/config.py`, `core/gitlab_client.py`, `core/jira_client.py`, `core/telegram.py`, `core/tickets.py`, `core/ui_theme.py` (`test_ui_theme.py`), `core/updater.py` (`test_updater.py`, also guards that CI stamps `core/version.py`), `app/api.py` (`test_api.py`), and `tools/make_icons.py` plus the committed icons and their use in `build.spec` (`test_icons.py`). Frontend: vitest suite in `app/web/__tests__/`.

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
