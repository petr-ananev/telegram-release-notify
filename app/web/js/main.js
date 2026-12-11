import { api } from './api.js';
import { initModal } from './modal.js';
import * as rules from './rules.js';
import * as run from './run.js';
import * as settings from './settings.js';
import * as theme from './theme.js';
import * as update from './update.js';
import { $, esc } from './util.js';

const SCREENS = ['run', 'rules', 'connections', 'team', 'appearance'];

export function showScreen(name) {
    SCREENS.forEach((s) => ($('screen-' + s).hidden = s !== name));
    document.querySelectorAll('.nav-item').forEach((n) => n.classList.toggle('on', n.dataset.screen === name));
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
    window.updateProgress = update.progress;

    document.querySelectorAll('.nav-item').forEach((n) => (n.onclick = () => showScreen(n.dataset.screen)));
    if (!linksBound) {
        document.addEventListener('click', openExternalLinks);
        linksBound = true;
    }
    initModal();

    try {
        const s = await api.get_settings();
        theme.init(s.theme);
        settings.init(s);
        run.init(s, showScreen);
        rules.init({ onSaved: run.applyRetarget }).catch(() => {});
        update.init(s.app_version).catch(() => {});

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
