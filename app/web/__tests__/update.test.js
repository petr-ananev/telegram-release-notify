import { describe, expect, it } from 'vitest';
import * as update from '../js/update.js';

const $ = (id) => document.getElementById(id);
const URL = 'https://github.com/r/releases/tag/v2.0.0';
const NEWER = { current: 'v1.0.0', latest: 'v2.0.0', newer: true, dev: false, url: URL, can_install: true, reason: null };
const flush = () => new Promise((r) => setTimeout(r, 0));
const visible = (id) => !$(id).hidden && !$(id).closest('[hidden]');

describe('update', () => {
    it('shows the app version and stays quiet when up to date', async () => {
        mockApi.check_update.mockResolvedValue({ ...NEWER, current: 'v2.0.0', newer: false });
        await update.init('v2.0.0');
        expect($('update-version').textContent).toBe('v2.0.0');
        expect(visible('update-msg')).toBe(false);
        expect(visible('update-install')).toBe(false);
    });

    it('offers a newer release found on startup', async () => {
        mockApi.check_update.mockResolvedValue(NEWER);
        await update.init('v1.0.0');
        expect($('update-msg').textContent).toBe('Доступна v2.0.0');
        expect(visible('update-install')).toBe(true);
        expect($('update-page').getAttribute('href')).toBe(URL);
        expect($('update-page').textContent).toBe('что нового');
    });

    it('ignores startup errors', async () => {
        mockApi.check_update.mockResolvedValue({ current: 'v1.0.0', error: 'offline' });
        await update.init('v1.0.0');
        expect(visible('update-msg')).toBe(false);
    });

    it('does not offer a release to a dev build on startup', async () => {
        mockApi.check_update.mockResolvedValue({ ...NEWER, current: 'dev', newer: false, dev: true });
        await update.init('');
        expect($('update-version').textContent).toBe('dev');
        expect(visible('update-install')).toBe(false);
    });

    it('manual check reports the latest version and errors', async () => {
        mockApi.check_update.mockResolvedValue({ ...NEWER, current: 'v2.0.0', newer: false });
        await update.init('v2.0.0');
        $('update-check').click();
        await flush();
        expect($('update-msg').textContent).toBe('Установлена последняя версия');

        mockApi.check_update.mockResolvedValue({ current: 'v2.0.0', error: '403 rate limit' });
        $('update-check').click();
        await flush();
        expect($('update-msg').textContent).toBe('Не удалось проверить: 403 rate limit');
    });

    it('manual check offers the latest release to a dev build', async () => {
        mockApi.check_update.mockResolvedValue({ ...NEWER, current: 'dev', newer: false, dev: true });
        await update.init('dev');
        $('update-check').click();
        await flush();
        expect($('update-msg').textContent).toBe('Доступна v2.0.0');
        expect(visible('update-install')).toBe(true);
    });

    it('links to the release page with a reason when it cannot install', async () => {
        mockApi.check_update.mockResolvedValue({ ...NEWER, can_install: false, reason: 'translocated' });
        await update.init('v1.0.0');
        expect($('update-msg').textContent).toContain('Доступна v2.0.0');
        expect($('update-msg').textContent).toContain('Программы');
        expect(visible('update-install')).toBe(false);
        expect($('update-page').textContent).toBe('скачать');
    });

    it('installs with progress and then waits for the restart', async () => {
        mockApi.check_update.mockResolvedValue(NEWER);
        let finish;
        mockApi.install_update.mockReturnValue(new Promise((r) => (finish = r)));
        await update.init('v1.0.0');
        $('update-install').click();
        expect($('update-install').disabled).toBe(true);
        expect($('update-check').disabled).toBe(true);
        update.progress(42);
        expect($('update-msg').textContent).toBe('Скачиваю… 42%');
        finish({ ok: true });
        await flush();
        expect($('update-msg').textContent).toBe('Перезапуск…');
        expect($('update-install').disabled).toBe(true);
    });

    it('shows an install error with a manual download link', async () => {
        mockApi.check_update.mockResolvedValue(NEWER);
        mockApi.install_update.mockResolvedValue({ ok: false, reason: 'readonly', error: 'readonly', url: URL });
        await update.init('v1.0.0');
        $('update-install').click();
        await flush();
        expect($('update-msg').textContent).toBe('Не удалось обновить: нет прав на запись в папку приложения');
        expect($('update-page').textContent).toBe('скачать вручную');
        expect($('update-install').disabled).toBe(false);
        update.progress(10);
        expect($('update-msg').textContent).toContain('Не удалось обновить');
    });

    it('asks to wait while another operation runs', async () => {
        mockApi.check_update.mockResolvedValue(NEWER);
        mockApi.install_update.mockResolvedValue({ error: 'busy' });
        await update.init('v1.0.0');
        $('update-install').click();
        await flush();
        expect($('update-msg').textContent).toBe('Дождитесь окончания текущей операции');
        expect($('update-install').disabled).toBe(false);
    });
});
