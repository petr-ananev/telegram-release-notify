import { describe, expect, it } from 'vitest';
import * as theme from '../js/theme.js';

const choice = (v) => document.querySelector(`[data-theme-choice="${v}"]`);

describe('XP colour schemes', () => {
    it('init applies the scheme and marks its card', () => {
        theme.init('olive');
        expect(document.documentElement.dataset.theme).toBe('olive');
        expect(choice('olive').classList.contains('on')).toBe(true);
        expect(choice('blue').classList.contains('on')).toBe(false);
        expect(theme.currentTheme()).toBe('olive');
    });

    it('unknown and legacy values fall back to blue', () => {
        for (const v of ['dark', 'light', 'system', undefined, 'pink']) {
            theme.init(v);
            expect(document.documentElement.dataset.theme).toBe('blue');
        }
    });

    it('clicking a card switches and persists the scheme', () => {
        theme.init('blue');
        choice('silver').click();
        expect(document.documentElement.dataset.theme).toBe('silver');
        expect(mockApi.set_ui_prefs).toHaveBeenCalledWith({ theme: 'silver' });
    });

    it('a failing set_ui_prefs keeps the applied scheme', async () => {
        mockApi.set_ui_prefs.mockRejectedValue(new Error('x'));
        theme.init('blue');
        await theme.setTheme('olive');
        expect(document.documentElement.dataset.theme).toBe('olive');
    });
});
