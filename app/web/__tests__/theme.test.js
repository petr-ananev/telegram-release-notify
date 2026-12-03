import { describe, expect, it, vi } from 'vitest';
import { applyTheme, currentTheme, init, setTheme } from '../js/theme.js';

const themeAttr = () => document.documentElement.dataset.theme;

describe('theme', () => {
    it('applies explicit themes', () => {
        applyTheme('dark');
        expect(themeAttr()).toBe('dark');
        applyTheme('light');
        expect(themeAttr()).toBe('light');
    });

    it('system follows prefers-color-scheme', () => {
        __media.dark = true;
        applyTheme('system');
        expect(themeAttr()).toBe('dark');
        expect(currentTheme()).toBe('system');
    });

    it('reacts to OS change only in system mode', () => {
        init('system');
        expect(themeAttr()).toBe('light');
        __media.dark = true;
        fireMediaChange();
        expect(themeAttr()).toBe('dark');
        applyTheme('light');
        fireMediaChange();
        expect(themeAttr()).toBe('light');
    });

    it('marks the active choice on cards and the mini toggle', () => {
        applyTheme('dark');
        const on = [...document.querySelectorAll('[data-theme-choice].on')].map((b) => b.dataset.themeChoice);
        expect(on).toEqual(['dark', 'dark']);
    });

    it('setTheme persists via set_ui_prefs', async () => {
        await setTheme('light');
        expect(mockApi.set_ui_prefs).toHaveBeenCalledWith({ theme: 'light' });
    });

    it('clicking a theme card switches and persists', () => {
        init('system');
        document.querySelector('.theme-card[data-theme-choice="dark"]').click();
        expect(themeAttr()).toBe('dark');
        expect(mockApi.set_ui_prefs).toHaveBeenCalledWith({ theme: 'dark' });
    });
});

describe('theme robustness', () => {
    it('setTheme survives persist failure and still applies', async () => {
        const spy = vi.spyOn(console, 'error').mockImplementation(() => {});
        mockApi.set_ui_prefs.mockRejectedValue(new Error('x'));
        await expect(setTheme('dark')).resolves.toBeUndefined();
        expect(themeAttr()).toBe('dark');
        expect(spy).toHaveBeenCalled();
        spy.mockRestore();
    });

    it('mini toggle marks system', () => {
        applyTheme('system');
        const on = [...document.querySelectorAll('.theme-mini [data-theme-choice].on')].map((b) => b.dataset.themeChoice);
        expect(on).toEqual(['system']);
    });
});
