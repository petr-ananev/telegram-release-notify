import json
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from core import rules as rules_mod

APP_NAME = "release-notify"
THEMES = ("blue", "olive", "silver")   # цветовые схемы Windows XP
INPUT_MODES = ("manual", "gitlab")
# Колонки списка тикетов с изменяемой шириной (доли, сумма = 1).
TICKET_COLUMNS = ("key", "task", "flow", "why")

_LOCK = threading.Lock()


def settings_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / APP_NAME / "settings.json"


@dataclass
class Config:
    bot_token: str = ""
    chat_id: str = ""
    jira_host: str = ""
    jira_username: str = ""
    jira_password: str = ""
    qa_testers: list[str] = field(default_factory=list)
    qa_lead: str = ""
    telegram_proxy: str = ""
    gitlab_host: str = ""
    gitlab_token: str = ""
    gitlab_project: str = ""
    theme: str = "blue"
    last_input_mode: str = "manual"
    ticket_columns: dict = field(default_factory=dict)
    rules: dict = field(default_factory=rules_mod.default_ruleset)
    jira_fields: dict = field(default_factory=dict)   # кэш каталога полей JIRA

    def is_valid(self) -> bool:
        return all([self.bot_token, self.chat_id, self.jira_host,
                    self.jira_username, self.jira_password])

    def gitlab_ready(self) -> bool:
        return all([self.gitlab_host, self.gitlab_token, self.gitlab_project])


_ENV_MAP = {
    "bot_token": "BOT_TOKEN",
    "chat_id": "CHAT_ID",
    "jira_host": "JIRA_HOST",
    "jira_username": "JIRA_USERNAME",
    "jira_password": "JIRA_PASSWORD",
    "qa_lead": "JIRA_QA_LEAD",
    "telegram_proxy": "TELEGRAM_PROXY",
    "gitlab_host": "GITLAB_HOST",
    "gitlab_token": "GITLAB_TOKEN",
    "gitlab_project": "GITLAB_PROJECT",
}


def _read_json(p: Path) -> dict:
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(p: Path, data: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def _choice(value, allowed: tuple[str, ...], default: str) -> str:
    return value if value in allowed else default


def ticket_columns(value) -> dict:
    """Доли колонок списка тикетов, нормированные к сумме 1; {} если значение некорректно."""
    if not isinstance(value, dict) or set(value) != set(TICKET_COLUMNS):
        return {}
    nums = [value[c] for c in TICKET_COLUMNS]
    if not all(isinstance(n, (int, float)) and not isinstance(n, bool) and n > 0 for n in nums):
        return {}
    total = sum(nums)
    return {c: round(value[c] / total, 4) for c in TICKET_COLUMNS}


def load_config(path: Path | None = None, load_env_file: bool = True) -> Config:
    """settings.json приоритетнее; отсутствующие в нём ключи берутся из env/.env."""
    if load_env_file:
        load_dotenv()
    data = _read_json(path or settings_path())

    cfg = Config()
    for attr, env_key in _ENV_MAP.items():
        json_value = data.get(attr)
        if json_value is not None and not isinstance(json_value, str):
            json_value = str(json_value)
        value = json_value or os.environ.get(env_key, "")
        setattr(cfg, attr, value.strip())

    testers = data.get("qa_testers")
    if isinstance(testers, list):
        cfg.qa_testers = [str(u).strip() for u in testers if str(u).strip()]
    else:
        raw = os.environ.get("JIRA_QA_TESTERS", "")
        cfg.qa_testers = [u.strip() for u in raw.split(",") if u.strip()]

    # UI-настройки живут только в settings.json, без env-fallback.
    cfg.theme = _choice(data.get("theme"), THEMES, "blue")   # light/dark/system из старых версий → blue
    cfg.last_input_mode = _choice(data.get("last_input_mode"), INPUT_MODES, "manual")
    cfg.ticket_columns = ticket_columns(data.get("ticket_columns"))
    cfg.rules = rules_mod.load(data.get("rules"))
    cfg.jira_fields = data["jira_fields"] if isinstance(data.get("jira_fields"), dict) else {}
    return cfg


def save_config(cfg: Config, path: Path | None = None) -> None:
    with _LOCK:
        _write_json(path or settings_path(), cfg.__dict__)


def update_settings(patch: dict, path: Path | None = None) -> None:
    """Частичное обновление settings.json: меняет только ключи из patch,
    значения из env в файл не попадают."""
    p = path or settings_path()
    with _LOCK:
        data = _read_json(p)
        data.update(patch)
        _write_json(p, data)
