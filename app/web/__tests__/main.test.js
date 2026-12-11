import { describe, expect, it, vi } from 'vitest';
import { boot, openExternalLinks, showScreen } from '../js/main.js';

const $ = (id) => document.getElementById(id);

describe('main', () => {
    it('starts on «Запуск» when settings are valid and removes booting', async () => {
        await boot();
        expect($('screen-run').hidden).toBe(false);
        expect($('screen-connections').hidden).toBe(true);
        expect(document.querySelector('.nav-item.on').dataset.screen).toBe('run');
        expect(document.documentElement.classList.contains('booting')).toBe(false);
    });

    it('starts on «Подключения» with a banner when settings are invalid', async () => {
        mockApi.get_settings.mockResolvedValue({ ...DEFAULT_SETTINGS, valid: false });
        await boot();
        expect($('screen-connections').hidden).toBe(false);
        expect($('settings-banner').classList.contains('hidden')).toBe(false);
    });

    it('applies the saved theme', async () => {
        mockApi.get_settings.mockResolvedValue({ ...DEFAULT_SETTINGS, theme: 'dark' });
        await boot();
        expect(document.documentElement.dataset.theme).toBe('dark');
    });

    it('exposes python callbacks on window', async () => {
        await boot();
        expect(typeof window.appendLog).toBe('function');
        expect(typeof window.ticketProgress).toBe('function');
        expect(typeof window.telegramProgress).toBe('function');
        expect(typeof window.updateProgress).toBe('function');
    });

    it('sidebar navigates between screens', async () => {
        await boot();
        document.querySelector('.nav-item[data-screen="team"]').click();
        expect($('screen-team').hidden).toBe(false);
        expect($('screen-run').hidden).toBe(true);
    });

    it('restores the last input mode', async () => {
        mockApi.get_settings.mockResolvedValue({ ...DEFAULT_SETTINGS, last_input_mode: 'gitlab', gitlab_ready: true });
        await boot();
        expect(document.querySelector('#mode-seg .on').dataset.mode).toBe('gitlab');
    });

    it('shows a run banner and removes booting if get_settings fails', async () => {
        mockApi.get_settings.mockRejectedValue(new Error('bridge down'));
        await boot();
        expect(document.documentElement.classList.contains('booting')).toBe(false);
        expect($('screen-run').hidden).toBe(false);
        expect($('run-banner').classList.contains('hidden')).toBe(false);
        expect($('run-banner').textContent).toContain('Не удалось загрузить настройки: bridge down');
    });

    it('showScreen marks the active nav item', () => {
        showScreen('appearance');
        expect($('screen-appearance').hidden).toBe(false);
        expect(document.querySelector('.nav-item.on').dataset.screen).toBe('appearance');
    });
});

describe('external links', () => {
    const clickLink = (html) => {
        document.body.insertAdjacentHTML('beforeend', html);
        const a = document.body.lastElementChild;
        const ev = new MouseEvent('click', { bubbles: true, cancelable: true });
        openExternalLinks({ target: a, preventDefault: () => ev.preventDefault() });
        return ev;
    };

    it('opens http links without target in a new window instead of navigating the app', () => {
        const open = vi.spyOn(window, 'open').mockImplementation(() => null);
        const ev = clickLink('<a href="https://jira.x/browse/DEV-1">DEV-1</a>');
        expect(ev.defaultPrevented).toBe(true);
        expect(open).toHaveBeenCalledWith('https://jira.x/browse/DEV-1', '_blank');
        open.mockRestore();
    });

    it('leaves target=_blank and non-http links alone', () => {
        const open = vi.spyOn(window, 'open').mockImplementation(() => null);
        expect(clickLink('<a href="https://x" target="_blank">x</a>').defaultPrevented).toBe(false);
        expect(clickLink('<a href="#top">x</a>').defaultPrevented).toBe(false);
        expect(open).not.toHaveBeenCalled();
        open.mockRestore();
    });
});
