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

    it('double click on the title bar toggles maximize, but not on its buttons', () => {
        win.init();
        $('titlebar').dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
        expect(mockApi.window_toggle_maximize).toHaveBeenCalledTimes(1);
        $('win-min').dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
        expect(mockApi.window_toggle_maximize).toHaveBeenCalledTimes(1);
    });

    it('python reports maximize/restore done outside the caption buttons', () => {
        win.init();
        window.windowState(true);
        expect($('app-window').classList.contains('maximized')).toBe(true);
        window.windowState(false);
        expect($('app-window').classList.contains('maximized')).toBe(false);
    });

    it('setTitle updates the caption and the address bar', () => {
        win.setTitle('Правила', 'Release Notify\\Правила');
        expect($('win-title').textContent).toBe('Release Notify — Правила');
        expect(document.title).toBe('Release Notify — Правила');
        expect($('addr-text').textContent).toBe('Release Notify\\Правила');
    });

    it('the size grip resizes from the starting window size', async () => {
        mockApi.window_size.mockResolvedValue({ width: 1120, height: 720 });
        win.init();
        $('size-grip').dispatchEvent(new MouseEvent('pointerdown', { clientX: 10, clientY: 10, bubbles: true }));
        await vi.waitFor(() => expect(mockApi.window_size).toHaveBeenCalled());
        window.dispatchEvent(new MouseEvent('pointermove', { clientX: 60, clientY: 30 }));
        await vi.waitFor(() => expect(mockApi.window_resize).toHaveBeenCalledWith(1170, 740));
        window.dispatchEvent(new MouseEvent('pointerup', {}));
        mockApi.window_resize.mockClear();
        window.dispatchEvent(new MouseEvent('pointermove', { clientX: 90, clientY: 90 }));
        await new Promise((r) => setTimeout(r, 30));
        expect(mockApi.window_resize).not.toHaveBeenCalled();
    });
});
