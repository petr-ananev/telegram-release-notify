import { describe, expect, it } from 'vitest';
import { boot, showScreen } from '../js/main.js';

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
