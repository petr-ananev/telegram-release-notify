import { api } from './api.js';
import { initModal } from './modal.js';
import * as panes from './panes.js';
import * as rules from './rules.js';
import * as run from './run.js';
import * as settings from './settings.js';
import * as theme from './theme.js';
import { $, esc } from './util.js';
import * as win from './window.js';

const SCREENS = ['run', 'rules', 'connections', 'team', 'appearance'];
export const SCREEN_NAMES = { run: 'Запуск', rules: 'Правила', connections: 'Подключения', team: 'Команда QA', appearance: 'Оформление' };

// «Задачи» разделов, кроме «Запуска» (его задачи зависят от шага и рисуются в run.js):
// ссылки дублируют кнопки раздела, как панель задач Проводника XP.
const TASKS = {
    rules: [
        ['Добавить правило', 'btn-rule-add', 'add'],
        ['Обновить поля JIRA', 'btn-fields-refresh', 'refresh'],
        ['Импортировать правила…', 'btn-rules-import', 'open'],
        ['Экспортировать правила…', 'btn-rules-export', 'save'],
    ],
    connections: [
        ['Отправить тест в Telegram', 'btn-test-telegram'],
        ['Проверить JIRA', 'btn-test-jira'],
        ['Проверить GitLab', 'btn-test-gitlab'],
    ],
    team: [],
    appearance: [],
};

const HINTS = {
    rules: 'Правила проверяются сверху вниз, срабатывает первое подходящее. «Как сработает» показывает результат на тикетах последнего поиска.',
    connections: 'Telegram и JIRA обязательны. GitLab нужен только для режима «Из GitLab».',
    team: 'Тикет назначается репортеру, если он тестировщик, иначе — QA-лиду.',
    appearance: 'Цветовая схема применяется сразу и запоминается.',
};

export function showScreen(name) {
    SCREENS.forEach((s) => ($('screen-' + s).hidden = s !== name));
    document.querySelectorAll('.nav-item').forEach((n) => n.classList.toggle('on', n.dataset.screen === name));
    document.querySelectorAll('.tool-set').forEach((t) => (t.hidden = !t.dataset.for.split(' ').includes(name)));
    win.setTitle(SCREEN_NAMES[name], `Release Notify\\${SCREEN_NAMES[name]}`);
    if (name === 'run') {
        run.renderChrome();
        return;
    }
    if (name === 'rules') rules.onShow();
    panes.setTasks(TASKS[name].map(([label, id, icon]) => ({ label, icon, onClick: () => $(id).click() })));
    panes.setDetails(`<p>${esc(HINTS[name])}</p>`);
    panes.setStatus('');
    panes.setProgress(null);
}

// Обычная ссылка увела бы само окно приложения со страницы; http-ссылки без target
// открываем как новое окно — pywebview отдаёт его системному браузеру.
export function openExternalLinks(e) {
    const a = e.target?.closest?.('a[href]');
    if (!a || a.target === '_blank' || !/^https?:/i.test(a.getAttribute('href'))) return;
    e.preventDefault();
    window.open(a.href, '_blank');
}

let linksBound = false;

export async function boot() {
    // Python дёргает эти функции через evaluate_js — они должны быть глобальными.
    window.appendLog = run.appendLog;
    window.ticketProgress = run.ticketProgress;
    window.telegramProgress = run.telegramProgress;

    document.querySelectorAll('.nav-item').forEach((n) => (n.onclick = () => showScreen(n.dataset.screen)));
    if (!linksBound) {
        document.addEventListener('click', openExternalLinks);
        linksBound = true;
    }
    initModal();
    win.init();

    try {
        const s = await api.get_settings();
        theme.init(s.theme);
        settings.init(s);
        run.init(s, showScreen);
        rules.init({ onSaved: run.applyRetarget }).catch(() => {});

        if (s.valid) {
            showScreen('run');
        } else {
            settings.showSettingsBanner('Первый запуск: заполни обязательные поля, чтобы начать.');
            showScreen('connections');
        }
    } catch (e) {
        showScreen('run');
        run.showBanner(esc(`Не удалось загрузить настройки: ${e?.message || e}`));
    } finally {
        // даже если мост упал — окно не должно остаться пустым
        document.documentElement.classList.remove('booting');
    }
}

export function start() {
    if (globalThis.pywebview?.api?.get_settings) boot();
    else window.addEventListener('pywebviewready', boot, { once: true });
}
