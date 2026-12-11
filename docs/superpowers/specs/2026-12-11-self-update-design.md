# Самообновление приложения из GitHub Releases

## Цель

Коллеги обновляют приложение кнопкой, без ручного скачивания. Источник — GitHub Releases
публичного репозитория `petr-ananev/telegram-release-notify`: релиз появляется по тегу `v*`.
Windows и macOS (arm64, Intel).

## Версия

- `core/version.py`: `VERSION = "dev"` в репозитории.
- CI при сборке по тегу перезаписывает файл: `VERSION = "v1.3.0"`. Сборки с `main` остаются `dev`.
- Формат версии `vX.Y.Z`, сравнение числами. Неразобранная версия никогда не «новее».

## `core/updater.py` (без UI)

- `latest_release()` — `GET https://api.github.com/repos/<repo>/releases/latest` без токена →
  `Release(tag, url, assets)`; ошибка HTTP/сети — исключение.
- `parse_version(tag)`, `is_newer(latest, current)`.
- `pick_asset(assets, system, machine)` — `ReleaseNotify-windows.exe`, `ReleaseNotify-macos-arm64.zip`,
  `ReleaseNotify-macos-intel.zip`; иначе `None`.
- `install_target()` → `(путь, None)` или `(None, причина)`:
  - `source` — запуск из исходников;
  - `not_bundle` — на macOS исполняемый файл не внутри `.app`;
  - `translocated` — путь содержит `/AppTranslocation/` (запуск из «Загрузок» без переноса);
  - `readonly` — нет прав на запись в папку приложения;
  - `unsupported` — другая ОС.
- `download(url, dest, size, progress)` — потоково, в ту же папку, что и приложение (атомарное
  переименование); проверка размера; при ошибке файл удаляется.
- Windows: `apply_windows(exe, new)` — `exe → exe.old`, `new → exe`, откат при ошибке второго шага.
  Запущенный exe переименовать можно, перезаписать нельзя. Имя файла сохраняется — ярлыки работают.
- macOS: `apply_macos(bundle, zip, staging)` — `ditto -x -k` в `<папка>/.ReleaseNotify-update/`,
  `xattr -dr com.apple.quarantine`, старый `.app` → staging, новый → на место, откат при ошибке.
- `install(release, progress)` — всё вместе, возвращает путь для перезапуска; `UpdateError(reason)`.
- `restart(target)` — Windows: новый процесс с `PYINSTALLER_RESET_ENVIRONMENT=1` (иначе onefile-сборка
  возьмёт временную папку старого процесса); macOS: `open -n <bundle>`.
- `cleanup()` — при старте собранного приложения удаляет `exe.old`, `exe.download`, staging-папку;
  ошибки игнорируются.

## Api

- `get_settings` добавляет `app_version`.
- `check_update()` → `{current, latest, newer, dev, url, can_install, reason}` или `{current, error}`;
  релиз запоминается для установки.
- `install_update()` — под `_busy`; прогресс в JS через `updateProgress(pct)`; успех → перезапуск
  нового процесса и закрытие окна через полсекунды, ответ `{ok: true}`; ошибка → `{ok: false, error, url}`.

## UI (текущий интерфейс на `main`)

Блок `#update` внизу сайдбара под переключателем темы:

- версия (`v1.2.0` / `dev`) и кнопка «проверить обновления»;
- при запуске тихая проверка: если есть более новая версия — «Доступна vX» и кнопка
  «Обновить и перезапустить», ссылка «что нового» на страницу релиза; ошибки на старте не показываются;
- ручная проверка: «последняя версия», ошибка текстом; у `dev`-сборки ручная проверка предлагает
  поставить последний релиз;
- установка невозможна (`can_install: false`) — вместо кнопки ссылка «скачать» и причина;
- во время установки «Скачиваю… N%», затем «Перезапуск…»; ошибка — текст и ссылка «скачать вручную».

## Ошибки

- Нет сети / лимит GitHub API (60 запросов в час с IP) — на старте молча, при ручной проверке текстом.
- Сбой подмены — откат к старому файлу, ссылка на релиз.
- Во время выполнения переводов установка отклоняется (`busy`).

## Тесты

- `tests/test_updater.py`: версии, выбор файла, разбор ответа API, `install_target` во всех ветках,
  скачивание (прогресс, несовпадение размера), подмена и откат на Windows и macOS, `cleanup`, `restart`.
- `tests/test_api.py`: `check_update`, `install_update` (успех, ошибка, busy).
- `app/web/__tests__/update.test.js`: состояния блока.

## Вне рамок

Подпись приложений, дельта-обновления, автоматическая установка без клика, release notes в приложении.
