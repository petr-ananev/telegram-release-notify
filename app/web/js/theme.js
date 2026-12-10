import { api } from './api.js';

// Цветовые схемы Windows XP. Старые значения (light/dark/system) и мусор → blue.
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
