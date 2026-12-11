# release-notify

Инструмент для отправки уведомлений о релизе в Telegram-чат. Автоматически извлекает Jira-тикеты из коммитов, получает их информацию через JIRA API, меняет статусы и исполнителей, затем отправляет сообщение со ссылками. Доступен как desktop-приложение (приложение с боковым меню: запуск, правила, подключения, команда QA, оформление) и как CLI-скрипт.

## Как это работает

1. Из списка коммитов извлекаются номера Jira-тикетов (например, `DEV-12345`)
2. Для каждого тикета получается информация через JIRA API (заголовок, статус, reporter)
3. Целевой статус выбирают правила (экран «02 Правила», CLI использует те же), путь к нему ищется по `core/workflow_matrix.json`. Правила по умолчанию:
   - **Sub-task** с префиксом `BE` или `FE` в названии (`BE - …`, `FE …`), если это не первая сабтаска родителя с тем же префиксом → `Testing`
   - остальные **Sub-task** → `Closed`
   - **Bug** → `DEV Ready For Testing`
   - всё остальное (Task, Improvement) → `Testing`
4. Если итоговый статус тикета — один из QA-статусов правил (по умолчанию `Testing` / `DEV Ready For Testing`), меняется исполнитель. Это касается и сабтасок, и тикетов, которые уже были в этом статусе. «Не менять» не трогает ни статус, ни исполнителя; после неудачного перехода исполнитель тоже не меняется:
   - Если reporter в списке тестировщиков → назначается на reporter
   - Иначе → назначается на QA lead
5. Сообщение формируется и отправляется в Telegram-чат

Перед запуском в приложении видно, куда уйдёт каждый тикет и по какому правилу. Целевой статус можно поменять на один прогон: кликом по статусу или сразу для нескольких выделенных тикетов (Ctrl/Shift+клик). «Не менять статус» оставляет тикет только в сообщении. Тикеты, до которых нет пути, по умолчанию попадают в сообщение без изменений; тикеты, которые уже в целевом статусе, остаются в нём, но исполнитель для них меняется по общему правилу.

Ключи тикетов в списке — ссылки на задачи в JIRA, открываются в системном браузере. Ширину колонок списка можно менять, перетаскивая границы между ними (двойной клик — ширины по умолчанию). Ширины колонок и последний режим ввода («Вручную» / «Из GitLab») запоминаются.

Правила перевода настраиваются на экране «02 Правила»: упорядоченный список «если все условия → статус», срабатывает первое подходящее, в конце — «иначе». Условия строятся по полям JIRA проекта (тип, компонент, статус, метки, приоритет, версии, репортер и остальные поля проекта) и по вычисляемым полям: «Префикс названия» — первое слово названия (`BE`, `FE`, `AN`, `QA`…), «Тип родителя» — тип задачи, к которой относится сабтаска (`Bug`, `Task`, `New Feature`…), «Порядок сабтаски» — место среди сабтасок родителя с тем же префиксом. По умолчанию сабтаски багов не закрываются, а уходят в тестирование (статуса DEV Ready For Testing у сабтасок нет). Если у задачи несколько BE-сабтасок (или несколько FE), первая (созданная раньше) закрывается, остальные уходят в тестирование. Компонент для этого не годится: `Talys.SDE.BackEnd` стоит и на AN/QA-сабтасках. «Как сработает» показывает результат на тикетах последнего поиска ещё до сохранения. Правила хранятся в настройках, их можно экспортировать и импортировать в JSON; CLI использует те же правила.

## Требования

- Python 3.10+
- Доступ к JIRA API (username/password)
- Telegram бот с токеном

## Desktop app

Скачай сборку из [Releases](../../releases) (или собери: см. Building) и запусти:

- **Windows**: `ReleaseNotify-windows.exe`
- **macOS**: `ReleaseNotify-macos-arm64.zip` (Apple Silicon) или `ReleaseNotify-macos-intel.zip` (Intel) — распакуй и запусти `ReleaseNotify.app`

При первом запуске приложение откроет «Подключения» — заполни Telegram и JIRA, затем «Команду QA». Тема (светлая / тёмная / как в системе) — в «Оформлении» или переключателем внизу меню; на Windows под тему перекрашивается и заголовок окна.
Настройки хранятся в `%APPDATA%\release-notify\settings.json` (Windows) или `~/.config/release-notify/settings.json` (macOS).

### macOS: первый запуск

Приложение не подписано, Gatekeeper заблокирует обычный двойной клик. Один раз:
правый клик по `ReleaseNotify.app` → «Открыть» → «Открыть» в диалоге. Либо в терминале:

```bash
xattr -d com.apple.quarantine /путь/до/ReleaseNotify.app
```

Перед первым запуском перенеси `ReleaseNotify.app` в «Программы» (или другую свою папку): запущенное прямо из «Загрузок» приложение macOS открывает из временной копии, и обновиться оно не сможет.

### Обновление

Внизу бокового меню — версия приложения и «проверить». При запуске приложение само спрашивает GitHub Releases о последнем релизе; если он новее, появляется «Доступна vX» и кнопка «Обновить и перезапустить»: приложение скачивает сборку под свою систему, подменяет себя (exe на Windows, `.app` на macOS) и перезапускается. Настройки не затрагиваются. Если подмена невозможна (запуск из исходников, нет прав на папку, macOS запустил приложение из «Загрузок»), вместо кнопки — ссылка на релиз. Версия есть только у сборок из релизов (`v*`); сборки с `main` показывают `dev` и сами обновиться не предлагают, но по «проверить» поставят последний релиз.

## CLI

```bash
pip install -r requirements.txt
python release_notify.py QA 26.1.0 7 \
  "abc12345(BugFix DEV-12345 Fix something)"
```

Конфиг CLI: тот же `settings.json`, при его отсутствии — `.env` (см. `.env.example`).

| Параметр      | Описание |
|---------------|----------|
| `environment` | Название среды, на которую деплоится релиз (например, `QA`, `PROD`) |
| `release`     | Версия релиза (например, `26.1.0`) |
| `rc`          | Номер release candidate |
| `commit...`   | Ноль или несколько коммитов в формате `hash(Type TICKET-123 Description)` |
| `--tag`       | Тег релиза в GitLab (например, `26.1.0-rc7`) — вместо коммитов; тянет коммиты между тегом и предыдущим |

Пример запуска скрипта:

```bash
python release_notify.py QA 26.1.0 7 \
  "abc12345(BugFix DEV-12345 Fix something)" \
  "def67890(BugFix DEV-67890 Fix something else)"
```

Или взять коммиты из GitLab по тегу (нужны `GITLAB_HOST`/`GITLAB_TOKEN`/`GITLAB_PROJECT`; берутся коммиты между указанным тегом и предыдущим):

```bash
python release_notify.py QA 26.1.0 7 --tag 26.1.0-rc7
```

Скрипт:
1. Извлечёт тикеты DEV-12345 и DEV-67890 (из переданных коммитов или из GitLab по тегу)
2. Получит их информацию через JIRA API
3. Поменяет статусы по правилам (тикеты, для которых правило говорит «Не менять», пропустит) и assignee — тем, кто оказался в QA-статусе
4. Отправит сообщение в Telegram

### Переменные окружения (fallback, если нет settings.json)

| Переменная         | Описание |
|--------------------|----------|
| `BOT_TOKEN`        | Токен Telegram-бота (от [@BotFather](https://t.me/BotFather)) |
| `CHAT_ID`          | ID чата/группы куда отправлять сообщение |
| `JIRA_HOST`        | Хост Jira (например, `jira.yourcompany.com`) |
| `JIRA_USERNAME`    | Username для JIRA API |
| `JIRA_PASSWORD`    | Password для JIRA API |
| `JIRA_QA_TESTERS`  | Usernames тестировщиков через запятую (например, `user1,user2,user3`) |
| `JIRA_QA_LEAD`     | Username QA lead для назначения если reporter не в списке тестировщиков |
| `TELEGRAM_PROXY`   | Прокси для запросов к Telegram API (необязательно). Формат: `socks5://user:pass@host:port` или `http://user:pass@host:port` |
| `GITLAB_HOST`      | Хост GitLab (например, `gitlab.yourcompany.com`) — включает режим `--tag` / «Из GitLab» (необязательно) |
| `GITLAB_TOKEN`     | Access-токен GitLab (`PRIVATE-TOKEN`) |
| `GITLAB_PROJECT`   | Путь или числовой id проекта GitLab, например `group/repo` |

## Building

```bash
pip install -r requirements-dev.txt
python -m PyInstaller build.spec --noconfirm
# Windows: dist/ReleaseNotify.exe
# macOS:   dist/ReleaseNotify.app
```

PyInstaller не кросс-компилирует: сборка под Windows делается на Windows, под macOS — на macOS.

CI (`.github/workflows/build.yml`) на каждый пуш в `main` прогоняет тесты (pytest и vitest) и собирает все три варианта (Windows, macOS arm64, macOS Intel); при пуше тега `v*` вписывает тег в `core/version.py` (версия для самообновления) и публикует сборки в GitHub Releases — после этого приложения коллег предложат обновиться:

```bash
git tag v1.1.0 && git push origin v1.1.0
```

### Иконка

Иконка приложения — `assets/icon/icon.ico` (Windows) и `assets/icon/icon.icns` (macOS). Они генерируются из `assets/icon/icon.svg` (мастер) и `assets/icon/icon-small.svg` (для 16–32 px):

```bash
pip install playwright && playwright install chromium
python tools/make_icons.py
```

Сгенерированные файлы, включая `app/web/assets/favicon.ico`, лежат в git, поэтому CI браузер не нужен. Если на панели задач закреплён старый `dist/ReleaseNotify.exe`, Windows может показывать закэшированную иконку — открепи и закрепи заново.

## Development

```bash
pip install -r requirements-dev.txt
npm ci
python -m app.main    # UI из исходников
python -m pytest      # тесты
npx vitest run        # тесты фронтенда
```

## Пример сообщения в Telegram

```
📋 На QA 26.1.0-rc7:

DEV-12345 - Fix null pointer exception in payment flow

DEV-67890 - Update user profile page layout
```

Каждый тикет — кликабельная ссылка на соответствующую задачу в Jira.

## Структура проекта

```
.
├── release_notify.py       # тонкий CLI поверх core/
├── core/
│   ├── config.py            # Config, settings.json (%APPDATA%) / .env fallback
│   ├── rules.py              # конструктор правил: условия → целевой статус
│   ├── tickets.py            # извлечение тикетов из коммитов
│   ├── gitlab_client.py      # GitLab API: теги, previous_tag (semver), compare
│   ├── jira_client.py        # JIRA API, BFS по workflow_matrix, статусы, исполнители, каталог полей
│   ├── telegram.py           # сборка и отправка сообщения в Telegram
│   ├── ui_theme.py            # тема ОС, фон и заголовок окна
│   ├── updater.py             # самообновление из GitHub Releases
│   ├── version.py             # версия сборки ("dev"; CI вписывает тег)
│   ├── resources.py          # пути к ресурсам (исходники / PyInstaller)
│   └── workflow_matrix.json  # матрица переходов между статусами
├── app/
│   ├── main.py                # запуск pywebview-окна
│   ├── api.py                 # js_api мост между UI и core/
│   └── web/                   # UI: index.html, js/ (ES-модули), styles/ (темы), __tests__/ (vitest)
├── assets/icon/               # иконка приложения: SVG-исходники и сгенерированные .ico/.icns
├── tools/make_icons.py        # генератор иконок (Playwright + Pillow)
├── tests/                     # pytest
├── build.spec                  # PyInstaller-сборка (.exe на Windows, .app на macOS)
├── requirements.txt             # рантайм-зависимости (CLI + UI)
├── requirements-dev.txt         # + pytest, pyinstaller, pillow
├── package.json                 # vitest для тестов фронтенда
├── .env.example                 # шаблон .env (fallback-конфиг)
└── README.md
```

## Workflow Matrix

Файл `core/workflow_matrix.json` содержит матрицу возможных переходов между статусами для каждого типа тикета (Bug, Task, Sub-task, Improvement).

Структура:
```json
{
  "Bug": {
    "текущий_статус": {
      "целевой_статус": "название_transition"
    }
  }
}
```

Скрипт использует BFS для поиска кратчайшего пути от текущего статуса к целевому и проходит по цепочке переходов.
