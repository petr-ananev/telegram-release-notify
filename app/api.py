import json
import sys
import threading
from datetime import datetime
from pathlib import Path

import webview

from core import gitlab_client, jira_client, rules, updater
from core.config import INPUT_MODES, THEMES, Config, load_config, ticket_columns, update_settings
from core.telegram import build_message, send_telegram
from core.tickets import extract_jira_tickets
from core.ui_theme import apply_titlebar
from core.version import VERSION

RULES_FILE_TYPES = ("JSON (*.json)",)

# Поля, которые пишет экран настроек (03 Подключения + 04 Команда QA).
SETTINGS_FIELDS = (
    "bot_token", "chat_id", "telegram_proxy",
    "jira_host", "jira_username", "jira_password",
    "gitlab_host", "gitlab_token", "gitlab_project",
    "qa_testers", "qa_lead",
)


class Api:
    def __init__(self):
        # underscore-имена: pywebview не рефлексит приватные атрибуты js_api
        self._window = None         # проставляется в main.py после create_window
        self._hwnd = None           # HWND окна (только Windows), проставляется в main.py на before_show
        self._jira = None
        self._issues = {}           # key -> Issue
        self._targets = {}          # key -> (target, skip_reason)
        self._siblings = {}         # parent key -> сабтаски родителя (для условия «порядок сабтаски»)
        self._last_message = None   # для «Повторить отправку»
        self._release = None        # последний релиз из check_update — его и ставит install_update
        self._busy = False
        self._busy_lock = threading.Lock()

    # ── мост в JS ──
    def _js(self, fn: str, *args) -> None:
        if self._window:
            params = ", ".join(json.dumps(a, ensure_ascii=False) for a in args)
            try:
                self._window.evaluate_js(f"{fn}({params})")
            except Exception as e:
                # колбэки в UI — best-effort: сбой JS не должен прерывать выполнение
                print(f"evaluate_js failed: {e}", file=sys.stderr)

    def _log(self, line: str) -> None:
        self._js("appendLog", line)

    # ── защита от параллельных вызовов (каждый js_api-вызов — свой поток) ──
    def _guarded(self, fn):
        with self._busy_lock:
            if self._busy:
                return {"error": "busy"}
            self._busy = True
        try:
            return fn()
        finally:
            with self._busy_lock:
                self._busy = False

    # ── настройки ──
    @staticmethod
    def _config_from(data: dict) -> Config:
        return Config(
            bot_token=data.get("bot_token", ""),
            chat_id=data.get("chat_id", ""),
            jira_host=data.get("jira_host", ""),
            jira_username=data.get("jira_username", ""),
            jira_password=data.get("jira_password", ""),
            qa_testers=data.get("qa_testers", []),
            qa_lead=data.get("qa_lead", ""),
            telegram_proxy=data.get("telegram_proxy", ""),
            gitlab_host=data.get("gitlab_host", ""),
            gitlab_token=data.get("gitlab_token", ""),
            gitlab_project=data.get("gitlab_project", ""),
        )

    def get_settings(self) -> dict:
        cfg = load_config()
        return {**cfg.__dict__, "valid": cfg.is_valid(), "gitlab_ready": cfg.gitlab_ready(),
                "app_version": VERSION}

    def save_settings(self, data: dict) -> dict:
        cfg = self._config_from(data)
        update_settings({f: getattr(cfg, f) for f in SETTINGS_FIELDS})
        return {"valid": cfg.is_valid()}

    def set_ui_prefs(self, prefs: dict) -> dict:
        if not isinstance(prefs, dict):
            return {"ok": True}
        patch = {}
        if prefs.get("theme") in THEMES:
            patch["theme"] = prefs["theme"]
        if prefs.get("last_input_mode") in INPUT_MODES:
            patch["last_input_mode"] = prefs["last_input_mode"]
        columns = ticket_columns(prefs.get("ticket_columns"))
        if columns:
            patch["ticket_columns"] = columns
        if patch:
            update_settings(patch)
        return {"ok": True}

    def set_window_theme(self, theme: str) -> dict:
        """Красит нативный заголовок окна под эффективную тему (`dark`/`light`)."""
        if theme not in ("dark", "light"):
            return {"ok": False}
        return {"ok": apply_titlebar(self._hwnd, theme == "dark")}

    # ── правила ──
    def _catalog(self, matrix: dict, cached: list) -> list[dict]:
        return jira_client.merge_catalog(jira_client.base_catalog(matrix), cached or [])

    def get_rules(self) -> dict:
        cfg = load_config()
        matrix = jira_client.load_workflow_matrix(log=self._log)
        return {
            "ruleset": cfg.rules,
            "defaults": rules.default_ruleset(),
            "statuses": jira_client.all_statuses(matrix),
            "catalog": self._catalog(matrix, cfg.jira_fields.get("fields")),
            "fields_fetched_at": cfg.jira_fields.get("fetched_at"),
            "has_search": bool(self._issues),
        }

    def _resolve(self, ruleset: dict, matrix: dict, issue):
        res = rules.resolve(ruleset, issue.raw, self._siblings.get(rules.parent_key(issue.raw)))
        if res.target is None:
            return None, res.rule, "rule_keep"
        reason = jira_client.skip_reason(matrix, issue.fields.issuetype.name,
                                         issue.fields.status.name, res.target)
        return res.target, res.rule, reason

    def _ensure_siblings(self, ruleset: dict) -> None:
        if not rules.needs_siblings(ruleset) or self._jira is None:
            return
        missing = [i.raw for i in self._issues.values()
                   if rules.is_subtask(i.raw) and rules.parent_key(i.raw)
                   and rules.parent_key(i.raw) not in self._siblings]
        if missing:
            self._siblings.update(jira_client.load_siblings(self._jira, missing, log=self._log))

    def _retarget(self, ruleset: dict, matrix: dict) -> list[dict]:
        self._ensure_siblings(ruleset)
        out = []
        for issue in self._issues.values():
            target, rule, reason = self._resolve(ruleset, matrix, issue)
            self._targets[issue.key] = (target, reason)
            out.append({"key": issue.key, "target": target, "rule": rule, "skip_reason": reason})
        return out

    def save_rules(self, ruleset) -> dict:
        return self._guarded(lambda: self._save_rules(ruleset))

    def _save_rules(self, ruleset) -> dict:
        matrix = jira_client.load_workflow_matrix(log=self._log)
        errors = rules.validate(ruleset, jira_client.all_statuses(matrix))
        if errors:
            return {"ok": False, "errors": errors}
        update_settings({"rules": ruleset})
        return {"ok": True, "tickets": self._retarget(ruleset, matrix) if self._issues else []}

    def preview_rules(self, ruleset) -> dict:
        return self._guarded(lambda: self._preview_rules(ruleset))

    def _preview_rules(self, ruleset) -> dict:
        matrix = jira_client.load_workflow_matrix(log=self._log)
        errors = rules.validate(ruleset, jira_client.all_statuses(matrix))
        if errors:
            return {"errors": errors}
        if not self._issues:
            return {"rows": []}
        self._ensure_siblings(ruleset)
        rows = []
        for issue in self._issues.values():
            target, rule, reason = self._resolve(ruleset, matrix, issue)
            pos = rules.subtask_position(issue.raw, self._siblings.get(rules.parent_key(issue.raw)))
            rows.append({
                "key": issue.key,
                "type": issue.fields.issuetype.name,
                "components": rules.field_values(issue.raw.get("fields", {}), "components"),
                "order": f"{pos[0]} из {pos[1]}" if pos and pos[1] > 1 else "",
                "rule": rule,
                "target": target,
                "skip_reason": reason,
            })
        return {"rows": rows}

    def _search_projects(self) -> list[str]:
        return sorted({key.split("-")[0] for key in self._issues})

    def _store_fields(self, projects: list[str]) -> dict:
        data = {
            "fetched_at": datetime.now().isoformat(timespec="minutes"),
            "projects": projects,
            "fields": jira_client.field_catalog(self._jira, projects, log=self._log),
        }
        update_settings({"jira_fields": data})
        return data

    def _maybe_refresh_fields(self, cfg) -> None:
        projects = self._search_projects()
        cached = cfg.jira_fields
        if cached.get("fields") is not None and set(projects) <= set(cached.get("projects") or []):
            return
        try:
            self._store_fields(projects)
        except Exception as e:
            self._log(f"Не удалось загрузить поля JIRA: {e}")

    def refresh_jira_fields(self) -> dict:
        return self._guarded(self._refresh_jira_fields)

    def _refresh_jira_fields(self) -> dict:
        if not self._issues or self._jira is None:
            return {"error": "no_search"}
        try:
            data = self._store_fields(self._search_projects())
        except Exception as e:
            return {"error": "jira", "detail": str(e)[:200]}
        matrix = jira_client.load_workflow_matrix(log=self._log)
        return {"ok": True, "catalog": self._catalog(matrix, data["fields"]),
                "fields_fetched_at": data["fetched_at"]}

    def _dialog_path(self, kind, **kwargs) -> str | None:
        if not self._window:
            return None
        result = self._window.create_file_dialog(kind, file_types=RULES_FILE_TYPES, **kwargs)
        if not result:
            return None
        return result if isinstance(result, str) else result[0]

    def export_rules(self, ruleset) -> dict:
        path = self._dialog_path(webview.SAVE_DIALOG, save_filename="release-notify-rules.json")
        if not path:
            return {"ok": False, "cancelled": True}
        Path(path).write_text(json.dumps({"app": "release-notify", **ruleset}, ensure_ascii=False, indent=2),
                              encoding="utf-8")
        return {"ok": True, "path": path}

    def import_rules(self) -> dict:
        path = self._dialog_path(webview.OPEN_DIALOG)
        if not path:
            return {"cancelled": True}
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            return {"error": f"Не удалось прочитать файл: {e}"}
        if isinstance(data, dict):
            data.pop("app", None)
        matrix = jira_client.load_workflow_matrix(log=self._log)
        errors = rules.validate(data, jira_client.all_statuses(matrix))
        if errors:
            return {"error": "; ".join(errors[:3])}
        return {"ruleset": data}

    def test_telegram(self, data: dict) -> dict:
        cfg = self._config_from(data)
        ok, error = send_telegram(cfg, "✅ Release Notify: тестовое сообщение")
        return {"ok": ok, "error": error}

    def test_jira(self, data: dict) -> dict:
        cfg = self._config_from(data)
        try:
            jira = jira_client.connect(cfg)
            jira.myself()
            return {"ok": True, "error": ""}
        except Exception as e:
            return {"ok": False, "error": str(e)[:200]}

    def test_gitlab(self, data: dict) -> dict:
        cfg = self._config_from(data)
        try:
            gitlab_client.list_tags(cfg)
            return {"ok": True, "error": ""}
        except Exception as e:
            return {"ok": False, "error": str(e)[:200]}

    # ── список тегов для выпадающего списка в GitLab-режиме ──
    def get_gitlab_tags(self) -> dict:
        cfg = load_config()
        if not cfg.gitlab_ready():
            return {"error": "gitlab_config"}
        try:
            tags = gitlab_client.list_tags(cfg)
        except Exception as e:
            return {"error": "gitlab_fetch", "detail": str(e)[:200]}
        return {"tags": tags}

    # ── общий путь: строки коммитов → тикеты из JIRA ──
    def _fetch_tickets(self, cfg, commits: list[str]) -> dict:
        tickets = extract_jira_tickets(commits)
        if not tickets:
            return {"error": "no_tickets"}
        try:
            self._jira = jira_client.connect(cfg)
        except Exception as e:
            return {"error": "jira_connect", "detail": str(e)[:200]}
        issues, errors = jira_client.find_issues(self._jira, tickets, log=self._log)
        matrix = jira_client.load_workflow_matrix(log=self._log)
        self._issues = {i.key: i for i in issues}
        self._targets = {}
        self._siblings = {}
        self._ensure_siblings(cfg.rules)
        rows = []
        for issue in issues:
            issue_type = issue.fields.issuetype.name
            status = issue.fields.status.name
            target, rule, reason = self._resolve(cfg.rules, matrix, issue)
            self._targets[issue.key] = (target, reason)
            assignee = jira_client.pick_assignee(issue, cfg.qa_testers, cfg.qa_lead) or ""
            rows.append({
                "key": issue.key,
                "summary": issue.fields.summary,
                "type": issue_type,
                "status": status,
                "components": [c.name for c in (issue.fields.components or [])],
                "target": target,
                "rule": rule,
                "skip_reason": reason,
                "statuses": jira_client.statuses_for(matrix, issue_type, status),
                "assignee": assignee,
            })
        if issues:
            self._maybe_refresh_fields(cfg)
        return {
            "tickets": rows,
            "errors": errors,
            "qa_statuses": list(cfg.rules["qa_statuses"]),
            "commit_count": len(commits),
            "browse_url": f"https://{cfg.jira_host}/browse/",
        }

    # ── шаг «Найти»: ручная вставка ──
    def parse_and_fetch(self, commits_text: str) -> dict:
        return self._guarded(lambda: self._parse_and_fetch(commits_text))

    def _parse_and_fetch(self, commits_text: str) -> dict:
        cfg = load_config()
        if not cfg.is_valid():
            return {"error": "config"}
        lines = [l for l in commits_text.splitlines() if l.strip()]
        return self._fetch_tickets(cfg, lines)

    # ── шаг «Найти»: из GitLab по тегу ──
    def fetch_from_gitlab(self, tag: str) -> dict:
        return self._guarded(lambda: self._fetch_from_gitlab(tag))

    def _fetch_from_gitlab(self, tag: str) -> dict:
        cfg = load_config()
        if not cfg.is_valid():
            return {"error": "config"}
        if not cfg.gitlab_ready():
            return {"error": "gitlab_config"}
        tag = (tag or "").strip()
        if not tag:
            return {"error": "no_tag"}
        try:
            from_tag, to_tag, commits = gitlab_client.commits_for_tag(cfg, tag)
        except ValueError as e:
            return {"error": "no_previous_tag", "detail": str(e)}
        except Exception as e:
            return {"error": "gitlab_fetch", "detail": str(e)[:200]}
        self._log(f"GitLab: коммиты {from_tag} → {to_tag}")
        result = self._fetch_tickets(cfg, commits)
        if "error" not in result:
            result["from_tag"] = from_tag
            result["to_tag"] = to_tag
        return result

    # ── выполнение ──
    def _effective_target(self, key: str, overrides: dict):
        if key in overrides:
            return overrides[key]
        target, reason = self._targets.get(key, (None, None))
        # «уже в целевом статусе» — переходов нет, но исполнитель по-прежнему меняется
        return target if reason in (None, "already") else None

    def _process(self, cfg, matrix: dict, key: str, effective) -> dict:
        result = {"key": key, "ok": False, "skipped": False, "steps": 0,
                  "assignee": None, "detail": ""}
        issue = self._issues.get(key)
        if issue is None:
            result["detail"] = "тикет не загружен"
            return result
        if effective is None:
            self._log(f"  {key}: статус не меняется")
            result.update(ok=True, skipped=True, detail="статус не менялся")
            return result
        tr = jira_client.transition_to(self._jira, issue, matrix, effective, log=self._log)
        result.update(ok=tr.ok, steps=tr.steps, detail=tr.error)
        if tr.ok and jira_client.should_assign(effective, cfg.rules["qa_statuses"]):
            ar = jira_client.assign_qa(issue, cfg.qa_testers, cfg.qa_lead, log=self._log)
            result["assignee"] = ar.assignee
            if not ar.ok:
                result.update(ok=False, detail=ar.error)
        return result

    def execute(self, selected_keys: list, environment: str, release: str, rc: str,
                overrides: dict | None = None) -> dict:
        return self._guarded(lambda: self._execute(
            selected_keys, environment, release, rc, overrides or {}))

    def _execute(self, selected_keys, environment, release, rc, overrides) -> dict:
        cfg = load_config()
        matrix = jira_client.load_workflow_matrix(log=self._log)
        results = []

        self._log("Меняю статусы…")
        for key in selected_keys:
            self._js("ticketProgress", key, "running")
            result = self._process(cfg, matrix, key, self._effective_target(key, overrides))
            results.append(result)
            self._js("ticketProgress", key, "done", result)

        self._log("Отправляю в Telegram…")
        self._js("telegramProgress", "sending")
        items = [(k, self._issues[k].fields.summary)
                 for k in selected_keys if k in self._issues]
        self._last_message = build_message(cfg.jira_host, environment, release, rc, items)
        tg_ok, tg_error = send_telegram(cfg, self._last_message)
        self._log("✓ Готово" if tg_ok else f"⚠ {tg_error}")
        if not tg_ok:
            self._log("Сообщение, которое не ушло:")
            self._log(self._last_message)

        return {"results": results, "telegram_ok": tg_ok,
                "telegram_error": tg_error, "message": self._last_message}

    def retry_ticket(self, key: str, target) -> dict:
        return self._guarded(lambda: self._retry_ticket(key, target))

    def _retry_ticket(self, key: str, target) -> dict:
        if target is None:
            return {"key": key, "ok": True, "skipped": True, "steps": 0,
                    "assignee": None, "detail": "статус не менялся"}
        fail = {"key": key, "ok": False, "skipped": False, "steps": 0, "assignee": None}
        if self._jira is None:
            return {**fail, "detail": "нет подключения к JIRA"}
        try:
            self._issues[key] = self._jira.issue(key)
        except Exception as e:
            return {**fail, "detail": str(e)[:200]}
        cfg = load_config()
        matrix = jira_client.load_workflow_matrix(log=self._log)
        return self._process(cfg, matrix, key, target)

    # ── обновление приложения из GitHub Releases ──
    def check_update(self) -> dict:
        try:
            release = updater.latest_release()
        except Exception as e:
            return {"current": VERSION, "error": str(e)[:200]}
        self._release = release
        target, reason = updater.install_target()
        if target is not None and updater.pick_asset(release.assets) is None:
            reason = "no_asset"
        return {
            "current": VERSION,
            "latest": release.tag,
            "newer": updater.is_newer(release.tag, VERSION),
            "dev": updater.parse_version(VERSION) is None,
            "url": release.url,
            "can_install": reason is None,
            "reason": reason,
        }

    def install_update(self) -> dict:
        return self._guarded(self._install_update)

    def _install_update(self) -> dict:
        release = self._release
        if release is None:
            try:
                release = updater.latest_release()
            except Exception as e:
                return {"ok": False, "error": str(e)[:200], "url": updater.RELEASES_PAGE}
        try:
            target = updater.install(release, lambda pct: self._js("updateProgress", pct))
            updater.restart(target)
        except updater.UpdateError as e:
            return {"ok": False, "reason": e.reason, "error": str(e), "url": release.url}
        except Exception as e:
            return {"ok": False, "error": str(e)[:200], "url": release.url}
        self._close_soon()
        return {"ok": True}

    def _close_soon(self) -> None:
        # ответ должен успеть уйти в JS; новый экземпляр к этому времени ещё распаковывается
        if self._window:
            threading.Timer(0.5, self._window.destroy).start()

    def resend_telegram(self) -> dict:
        return self._guarded(lambda: self._resend_telegram())

    def _resend_telegram(self) -> dict:
        if not self._last_message:
            return {"ok": False, "error": "нет сообщения для повтора", "message": None}
        cfg = load_config()
        ok, error = send_telegram(cfg, self._last_message)
        return {"ok": ok, "error": error, "message": self._last_message}
