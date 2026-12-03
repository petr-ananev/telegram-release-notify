import { api } from './api.js';

const QUERY = '(prefers-color-scheme: dark)';
let current = 'system';

export const currentTheme = () => current;

export function resolveTheme(choice) {
    if (choice === 'light' || choice === 'dark') return choice;
    return window.matchMedia(QUERY).matches ? 'dark' : 'light';
}

export function applyTheme(choice) {
    current = choice;
    document.documentElement.dataset.theme = resolveTheme(choice);
    document.querySelectorAll('[data-theme-choice]').forEach((b) => b.classList.toggle('on', b.dataset.themeChoice === choice));
}

export async function setTheme(choice) {
    applyTheme(choice);
    await api.set_ui_prefs({ theme: choice });
}

function onSystemChange() {
    if (current === 'system') applyTheme('system');
}

export function init(choice) {
    applyTheme(choice || 'system');
    document.querySelectorAll('[data-theme-choice]').forEach((b) => (b.onclick = () => setTheme(b.dataset.themeChoice)));
    const mql = window.matchMedia(QUERY);
    mql.removeEventListener('change', onSystemChange);
    mql.addEventListener('change', onSystemChange);
}
