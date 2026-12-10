# XP-редизайн — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** перевести desktop-UI на стилистику Windows XP (компоновка «Проводник», своя рамка окна, схемы blue / olive / silver) без изменения бизнес-логики.

**Architecture:** окно pywebview становится frameless, рамку и кнопки окна рисует страница и управляет ими через новые методы `Api`. Разметка `index.html` переходит на каркас «заголовок → панель инструментов → адрес → (панель задач | раздел) → строка состояния»; JS-модули сохраняют логику и id, меняется только генерируемая разметка и несколько взаимодействий (выделение строк, массовые действия на панели инструментов, панель «Подробно»). Стили переписываются целиком: `tokens.css` — три схемы, `base.css` — XP-контролы, `screens.css` — разделы.

**Tech Stack:** Python 3.12+, pywebview 5.4, vanilla ES modules, vitest + jsdom, pytest.

Визуальный эталон — макет D из `.superpowers/brainstorm/1985-1796926134/content/win-variants.html` (локальный, в `.gitignore`): цвета Luna, градиенты заголовка, кнопок, панели задач, ListView.

---

## Файлы

| Файл | Что меняется |
|---|---|
| `core/config.py` | `THEMES = ("blue", "olive", "silver")`, дефолт `blue`, старые значения → `blue` |
| `core/ui_theme.py` | только `window_background(theme)` |
| `app/api.py` | минус `set_window_theme`/`_hwnd`, плюс `window_*` |
| `app/main.py` | frameless, события maximized/restored |
| `app/web/index.html` | новый каркас окна, панели инструментов разделов, панель задач, строка состояния |
| `app/web/js/window.js` (новый) | кнопки заголовка, двойной клик, размерный уголок, заголовок/адрес |
| `app/web/js/main.js` | `showScreen` переключает наборы инструментов и «Задачи», вызывает `window.js` |
| `app/web/js/theme.js` | схемы без `matchMedia` |
| `app/web/js/run.js` | выделение кликом, массовые действия на панели инструментов, «Подробно», прогресс, XP-разметка строк |
| `app/web/js/columns.js` | колонка исполнителя 120px с заголовком |
| `app/web/js/modal.js` | кнопка «OK» |
| `app/web/js/settings.js`, `rules.js`, `status-picker.js`, `rule-popover.js` | только разметка/классы |
| `app/web/styles/*.css` | переписываются |
| `test-setup.js`, `app/web/__tests__/*`, `tests/*` | под новое поведение |

---

### Task 1: Схемы XP в конфиге

**Files:** Modify `core/config.py:12,38,120`; Test `tests/test_config.py`

- [ ] **Step 1: тест** — в `tests/test_config.py`:

```python
@pytest.mark.parametrize("raw, expected", [
    ("olive", "olive"), ("silver", "silver"), ("blue", "blue"),
    ("dark", "blue"), ("light", "blue"), ("system", "blue"), (None, "blue"),
])
def test_theme_is_xp_scheme(tmp_path, monkeypatch, raw, expected):
    ...  # пишет {"theme": raw} в settings.json так же, как соседние тесты, и проверяет load_config().theme
```
- [ ] **Step 2:** `python -m pytest tests/test_config.py -q` — падает (`dark` возвращается как есть).
- [ ] **Step 3:** `THEMES = ("blue", "olive", "silver")`, `theme: str = "blue"`, `_choice(data.get("theme"), THEMES, "blue")`.
- [ ] **Step 4:** тесты зелёные; поправить существующие тесты, ожидавшие `system`.
- [ ] **Step 5:** commit `feat(config): XP colour schemes instead of light/dark`.

### Task 2: `ui_theme` без DWM

**Files:** Modify `core/ui_theme.py`; Test `tests/test_ui_theme.py`

- [ ] **Step 1: тесты** — `tests/test_ui_theme.py` целиком:

```python
from core import ui_theme

def test_window_background_per_scheme():
    assert ui_theme.window_background("blue") == "#ECE9D8"
    assert ui_theme.window_background("olive") == "#ECE9D8"
    assert ui_theme.window_background("silver") == "#E0DFE3"

def test_window_background_unknown_falls_back_to_blue():
    assert ui_theme.window_background("dark") == "#ECE9D8"
```
- [ ] **Step 2:** запуск — падает.
- [ ] **Step 3:** `core/ui_theme.py`:

```python
"""Цвет окна до загрузки страницы — лицо диалога выбранной схемы XP (без белой вспышки)."""

FACE = {"blue": "#ECE9D8", "olive": "#ECE9D8", "silver": "#E0DFE3"}


def window_background(theme: str) -> str:
    return FACE.get(theme, FACE["blue"])
```
- [ ] **Step 4:** тесты зелёные (кроме `app/main.py`/`api.py`, починятся в Task 3–4).
- [ ] **Step 5:** commit вместе с Task 3.

### Task 3: методы окна в `Api`

**Files:** Modify `app/api.py`; Test `tests/test_api.py`

- [ ] **Step 1: тесты** (фикстура `api` уже есть):

```python
def test_window_controls(api):
    win = MagicMock(width=1120, height=720)
    api._window = win
    assert api.window_minimize() == {"ok": True}
    win.minimize.assert_called_once()
    assert api.window_toggle_maximize() == {"maximized": True}
    win.maximize.assert_called_once()
    assert api.window_toggle_maximize() == {"maximized": False}
    win.restore.assert_called_once()
    assert api.window_size() == {"width": 1120, "height": 720}
    api.window_resize(500, 300)
    win.resize.assert_called_with(960, 620)          # не меньше MIN_SIZE
    api.window_resize(1300.7, 800)
    win.resize.assert_called_with(1300, 800)
    api.window_close()
    win.destroy.assert_called_once()

def test_window_controls_without_window(api):
    api._window = None
    assert api.window_minimize() == {"ok": False}
    assert api.window_size() == {"width": 0, "height": 0}

def test_set_window_theme_removed(api):
    assert not hasattr(api, "set_window_theme")
```
Удалить тесты `test_set_window_theme_*`.
- [ ] **Step 2:** запуск — падает.
- [ ] **Step 3:** в `Api`: `MIN_SIZE = (960, 620)` (модульная константа, её же использует `main.py`), `self._maximized = False`, убрать `_hwnd`, `set_window_theme`, импорт `apply_titlebar`:

```python
    # ── окно без системной рамки: кнопки заголовка и размерный уголок ──
    def window_minimize(self) -> dict:
        if not self._window:
            return {"ok": False}
        self._window.minimize()
        return {"ok": True}

    def window_toggle_maximize(self) -> dict:
        if self._window:
            (self._window.restore if self._maximized else self._window.maximize)()
            self._maximized = not self._maximized
        return {"maximized": self._maximized}

    def window_close(self) -> dict:
        if self._window:
            self._window.destroy()
        return {"ok": True}

    def window_size(self) -> dict:
        if not self._window:
            return {"width": 0, "height": 0}
        return {"width": int(self._window.width), "height": int(self._window.height)}

    def window_resize(self, width, height) -> dict:
        if self._window:
            self._window.resize(max(MIN_SIZE[0], int(width)), max(MIN_SIZE[1], int(height)))
        return {"ok": True}
```
- [ ] **Step 4:** тесты зелёные.
- [ ] **Step 5:** commit `feat(app): frameless window controls in Api`.

### Task 4: frameless-окно в `main.py`

**Files:** Modify `app/main.py`

- [ ] **Step 1:** `create_window(..., frameless=True, easy_drag=False, min_size=MIN_SIZE, background_color=window_background(theme))`.
- [ ] **Step 2:** `before_show` — только иконка при `FROM_SOURCE_ON_WINDOWS`; подписки:

```python
    def on_maximized():
        api._maximized = True

    def on_restored():
        api._maximized = False

    window.events.maximized += on_maximized
    window.events.restored += on_restored
```
- [ ] **Step 3:** `python -m pytest -q` зелёный; commit `feat(app): frameless XP window`.

### Task 5: каркас `index.html` и `window.js`

**Files:** Modify `app/web/index.html`, `app/web/js/main.js`, `test-setup.js`; Create `app/web/js/window.js`; Test `app/web/__tests__/window.test.js`, `main.test.js`

Каркас (id, на которые опираются JS и тесты, сохраняются):

```html
<div class="xwin" id="app-window">
  <div class="xtb pywebview-drag-region" id="titlebar">
    <span class="xtb-ico"></span><span class="ttl" id="win-title">Release Notify</span>
    <button class="xcap mn" id="win-min" title="Свернуть"></button>
    <button class="xcap mx" id="win-max" title="Развернуть"></button>
    <button class="xcap cl" id="win-close" title="Закрыть"></button>
  </div>
  <div class="xbody">
    <div class="xtool">
      <div class="tool-set" data-for="run">…</div>   <!-- #btn-back, #btn-preview, #bulk-move, #bulk-skip, #bulk-reset, #btn-main -->
      <div class="tool-set" data-for="rules">…</div> <!-- #btn-rule-add, #btn-fields-refresh, #btn-rules-import, #btn-rules-export, [data-action=rules-*] -->
      <div class="tool-set" data-for="connections team">…</div> <!-- [data-action=settings-cancel|settings-save] -->
      <div class="tool-set" data-for="appearance"></div>
    </div>
    <div class="xaddr"><span class="lbl">Адрес</span><span class="xaddr-box" id="addr-text"></span></div>
    <div class="xmain">
      <aside class="xtask">
        <div class="xpanel special"><div class="xpanel-h">…</div><div class="xpanel-b" id="task-actions"></div></div>
        <div class="xpanel"><div class="xpanel-h">Другие места</div><div class="xpanel-b">
          <button class="nav-item" data-screen="run">Запуск</button> … (5 штук)
        </div></div>
        <div class="xpanel"><div class="xpanel-h">Подробно</div><div class="xpanel-b" id="task-details"></div></div>
      </aside>
      <main class="content"> <!-- секции screen-* --> </main>
    </div>
    <div class="xstatus">
      <span class="grow" id="status-text"></span>
      <span class="xprog hidden" id="status-prog"><i></i></span>
      <span class="conn-row" id="side-conn-jira" data-state="off">JIRA <b></b></span> … telegram, gitlab
      <span class="grip" id="size-grip"></span>
    </div>
  </div>
</div>
```

- [ ] **Step 1: тесты** `window.test.js`:

```js
import { describe, expect, it, vi } from 'vitest';
import * as win from '../js/window.js';
const $ = (id) => document.getElementById(id);

describe('window chrome', () => {
    it('caption buttons call the api', async () => {
        mockApi.window_toggle_maximize.mockResolvedValue({ maximized: true });
        win.init();
        $('win-min').click();
        expect(mockApi.window_minimize).toHaveBeenCalled();
        $('win-max').click();
        await vi.waitFor(() => expect($('app-window').classList.contains('maximized')).toBe(true));
        $('win-close').click();
        expect(mockApi.window_close).toHaveBeenCalled();
    });
    it('double click on the title bar toggles maximize', () => {
        win.init();
        $('titlebar').dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
        expect(mockApi.window_toggle_maximize).toHaveBeenCalled();
    });
    it('setTitle updates the caption and the address bar', () => {
        win.setTitle('Правила', 'Release Notify\\Правила');
        expect($('win-title').textContent).toBe('Release Notify — Правила');
        expect($('addr-text').textContent).toBe('Release Notify\\Правила');
    });
    it('the size grip resizes from the starting size', async () => {
        mockApi.window_size.mockResolvedValue({ width: 1120, height: 720 });
        win.init();
        $('size-grip').dispatchEvent(new MouseEvent('pointerdown', { clientX: 10, clientY: 10, bubbles: true }));
        await vi.waitFor(() => expect(mockApi.window_size).toHaveBeenCalled());
        window.dispatchEvent(new MouseEvent('pointermove', { clientX: 60, clientY: 30 }));
        await vi.waitFor(() => expect(mockApi.window_resize).toHaveBeenCalledWith(1170, 740));
        window.dispatchEvent(new MouseEvent('pointerup', {}));
    });
});
```
В `test-setup.js`: убрать `set_window_theme`, добавить `window_minimize`, `window_toggle_maximize`, `window_close`, `window_size`, `window_resize`; `theme: 'blue'` в `DEFAULT_SETTINGS`; убрать заглушку `matchMedia`.
- [ ] **Step 2:** запуск vitest — падает (нет модуля).
- [ ] **Step 3:** `app/web/js/window.js`:

```js
import { api } from './api.js';
import { $ } from './util.js';

export function setTitle(screenName, address) {
    $('win-title').textContent = `Release Notify — ${screenName}`;
    $('addr-text').textContent = address;
}

const setMaximized = (on) => $('app-window').classList.toggle('maximized', !!on);

async function toggleMaximize() {
    try {
        setMaximized((await api.window_toggle_maximize()).maximized);
    } catch (e) {
        console.error('window_toggle_maximize failed', e);
    }
}

// Размер меняется только уголком: у окна без рамки нет системных ручек.
function bindGrip(grip) {
    grip.onpointerdown = async (e) => {
        e.preventDefault();
        const x0 = e.clientX, y0 = e.clientY;
        const start = await api.window_size();
        let frame = 0;
        const move = (ev) => {
            cancelAnimationFrame(frame);
            frame = requestAnimationFrame(() =>
                api.window_resize(start.width + ev.clientX - x0, start.height + ev.clientY - y0).catch(() => {}),
            );
        };
        const up = () => {
            window.removeEventListener('pointermove', move);
            window.removeEventListener('pointerup', up);
        };
        window.addEventListener('pointermove', move);
        window.addEventListener('pointerup', up);
    };
}

export function init() {
    $('win-min').onclick = () => api.window_minimize().catch(() => {});
    $('win-max').onclick = toggleMaximize;
    $('win-close').onclick = () => api.window_close().catch(() => {});
    $('titlebar').ondblclick = (e) => {
        if (!e.target.closest('button')) toggleMaximize();
    };
    bindGrip($('size-grip'));
}
```
`requestAnimationFrame` в jsdom есть; тест ждёт через `vi.waitFor`.
- [ ] **Step 4:** `main.js`: `SCREEN_NAMES = {run: 'Запуск', rules: 'Правила', connections: 'Подключения', team: 'Команда QA', appearance: 'Оформление'}`; `showScreen` дополнительно переключает `.tool-set` (`hidden` = `!dataset.for.split(' ').includes(name)`), вызывает `win.setTitle(SCREEN_NAMES[name], 'Release Notify\\' + SCREEN_NAMES[name])` и `renderTasks(name)` (заполняет `#task-actions` ссылками-кнопками раздела, тексты — из таблицы в Task 7). `boot()` вызывает `win.init()`. Тест `main.test.js`: `showScreen('rules')` показывает `.tool-set[data-for="rules"]` и ставит заголовок.
- [ ] **Step 5:** vitest зелёный; commit `feat(web): XP window chrome`.

### Task 6: схемы в `theme.js`

**Files:** Modify `app/web/js/theme.js`; Test `app/web/__tests__/theme.test.js` (переписать)

- [ ] **Step 1: тесты**: `init('olive')` ставит `data-theme="olive"` и класс `on` у `[data-theme-choice="olive"]`; `init('dark')` → `blue`; клик по `[data-theme-choice="silver"]` вызывает `set_ui_prefs({theme:'silver'})`; `set_window_theme` не вызывается.
- [ ] **Step 2:** запуск — падает.
- [ ] **Step 3:**

```js
import { api } from './api.js';

export const SCHEMES = ['blue', 'olive', 'silver'];
let current = 'blue';
export const currentTheme = () => current;
export const normalize = (choice) => (SCHEMES.includes(choice) ? choice : 'blue');

export function applyTheme(choice) {
    current = normalize(choice);
    document.documentElement.dataset.theme = current;
    document.querySelectorAll('[data-theme-choice]').forEach((b) => b.classList.toggle('on', b.dataset.themeChoice === current));
}

export async function setTheme(choice) {
    applyTheme(choice);
    try {
        await api.set_ui_prefs({ theme: current });
    } catch (e) {
        console.error('set_ui_prefs failed', e);
    }
}

export function init(choice) {
    applyTheme(choice);
    document.querySelectorAll('[data-theme-choice]').forEach((b) => (b.onclick = () => setTheme(b.dataset.themeChoice)));
}
```
- [ ] **Step 4:** зелёный; commit `feat(web): XP colour schemes`.

### Task 7: «Запуск» — выделение, панель инструментов, «Подробно», прогресс

**Files:** Modify `app/web/js/run.js`, `app/web/js/columns.js`; Test `run.test.js`, `columns.test.js`

Поведение:
1. Обычный клик по строке на шаге проверки → `selection = {key}`, `anchor = key`; Ctrl — переключить, Shift — диапазон от `anchor`.
2. `renderBulk()` (замена `renderBulkBar`): `#bulk-move`, `#bulk-skip`, `#bulk-reset` `disabled`, если `phase !== 'review' || selection.size === 0`. `#bulk-bar`, `#bulk-close`, `#bulk-count` удаляются; Esc по-прежнему снимает выделение.
3. `#btn-back` виден только в `done` и делает `onNewRun()`.
4. `#btn-main`: тексты «Найти тикеты» / `Выполнить (${n})` / «Выполняется…» / «Новый прогон».
5. `renderDetails()` пишет в `#task-details`: при одном выделенном тикете —
   `<b>KEY</b>`, `тип · компоненты`, `Правило: …` (или текст причины пропуска / «вручную»),
   `Путь: a → b → c` (из `statuses` для эффективной цели, если есть), `Исполнитель: login` или
   «не меняется»; иначе — `Выделите тикет, чтобы увидеть подробности.`
6. `renderStatus()` пишет в `#status-text`: `Тикетов: N` (+ ` · выделено M`), при `running` — `Выполнено k из n` и индикатор `#status-prog` (ширина `i` = k/n), в `done` — `Готово: ok из n без ошибок`.
7. Исполнитель в строке: `<span class="who"><i class="ico-user"></i>login</span>`, «не меняется» — `<span class="who none">не меняется</span>`, некому — `<span class="who warn">некому назначить</span>`.
8. Колонки: `template` = `18px key task flow 128px why`, заголовок получает `<span>Исполнитель</span>`, `FIXED_PX = 18 + 128 + 5 * 8 + 2`.
9. «Задачи» раздела «Запуск»: «Найти тикеты заново» (→ `onFind`), «Показать сообщение» (→ превью), «Сбросить выделение».

- [ ] **Step 1: тесты** (заменяют тесты плавающей панели):

```js
it('a plain click selects one row and fills the details panel', async () => {
    await load([T(), T({ key: 'DEV-2' })]);
    click(row('DEV-1'));
    expect([...state.selection]).toEqual(['DEV-1']);
    expect($('task-details').textContent).toContain('DEV-1');
    expect($('task-details').textContent).toContain('Исполнитель: ivanova');
    expect($('bulk-skip').disabled).toBe(false);
});
it('bulk buttons act on the selection and are disabled without it', async () => {
    await load([T(), T({ key: 'DEV-2' })]);
    expect($('bulk-skip').disabled).toBe(true);
    click(row('DEV-1'));
    click(row('DEV-2'), { ctrlKey: true });
    $('bulk-skip').click();
    expect(pill('DEV-1').textContent).toBe('не менять');
    expect(pill('DEV-2').textContent).toBe('не менять');
});
it('status bar shows counts and progress', async () => {
    await load([T(), T({ key: 'DEV-2' })]);
    expect($('status-text').textContent).toBe('Тикетов: 2');
});
```
Существующие тесты: `.av` → `.who`; `Выполнить · 1 →` → `Выполнить (1)`; клики с Ctrl/Shift — как раньше.
- [ ] **Step 2:** запуск — падают.
- [ ] **Step 3:** реализация по пунктам 1–9.
- [ ] **Step 4:** vitest зелёный; commit `feat(web): run screen in XP explorer layout`.

### Task 8: разметка остальных модулей

**Files:** Modify `settings.js`, `rules.js`, `status-picker.js`, `rule-popover.js`, `modal.js`, `index.html`; Tests по месту

- `settings.js`: чип тестировщика → `<span class="chip-user" data-login>` с `<i class="ico-user"></i>login<button class="chip-x" title="Удалить">✕</button>`; бейджи `#badge-*` остаются.
- `rules.js`: `.sw` → `<label class="rule-on"><span class="xcb${on}"></span>Включено</label>` с `data-act="toggle"` на label; остальное — классы.
- `modal.js`: `#modal-ok` закрывает окно (тест в `modal.test.js`).
- `index.html` «Оформление»: три `.scheme-card[data-theme-choice]` с мини-окном.
- [ ] Тесты: обновить селекторы (`.sw` → `[data-act="toggle"]`), добавить `modal-ok`.
- [ ] commit `feat(web): XP markup for rules, settings and dialogs`.

### Task 9: стили

**Files:** Rewrite `app/web/styles/tokens.css`, `base.css`, `screens.css`

- `tokens.css`: переменные для `[data-theme='blue'|'olive'|'silver']` — заголовок (`--tb-grad`, `--tb-text`, `--tb-shadow`), рамка (`--frame`), кнопки окна (`--cap-grad`, `--cap-close`, `--cap-glyph`), лицо (`--face`), панель задач (`--task-grad`, `--panel-h`, `--panel-h-text`, `--panel-b`, `--special-h`, `--special-b`), выделение (`--sel`, `--sel-text`), ссылки (`--link`, `--link-hover`), рамка группы (`--gb-border`, `--gb-label`), фокус кнопки (`--focus-glow`), вкладка/акцент (`--hot`).
- `base.css`: окно, заголовок, кнопки окна, XP-кнопки (`.xbtn`, `.btn-go`, `.link`), поля (`input`, `textarea`, `select`), `.xcb`, переключатели, рамки групп (`.panel`), ListView, меню (`.popover`, `.rule-pop`), информационная полоса (`.banner`, `.tg-banner`), диалог, строка состояния, `[hidden]`, `.hidden`.
- `screens.css`: разделы.
- [ ] Проверка: живое окно, скриншоты всех разделов в трёх схемах.
- [ ] commit `style(web): Windows XP look`.

### Task 10: документация и сборка

- [ ] `CLAUDE.md`, `README.md`: темы → схемы XP, frameless-окно, новые `window_*`, удалённый `set_window_theme`, `window.js`.
- [ ] `python -m pytest`, `npx vitest run` (из `D:\`), `python -m PyInstaller build.spec --noconfirm`.
- [ ] commit `docs: XP redesign`; `git push -u origin feature/xp-redesign`.
