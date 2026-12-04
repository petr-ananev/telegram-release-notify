import { describe, expect, it } from 'vitest';
import * as settings from '../js/settings.js';

const $ = (id) => document.getElementById(id);
const S = () => ({
    ...DEFAULT_SETTINGS,
    bot_token: 'tok',
    chat_id: '1',
    jira_host: 'jira.x',
    jira_username: 'u',
    jira_password: 'p',
    qa_testers: ['ivanova'],
    qa_lead: 'petrov',
});
const type = (id, value) => {
    $(id).value = value;
    $(id).dispatchEvent(new Event('input', { bubbles: true }));
};
const chipNames = () => [...document.querySelectorAll('#testers-chips .chip-user')].map((c) => c.dataset.login);
const leadChip = () => [...document.querySelectorAll('#lead-chip .chip-user')].map((c) => c.dataset.login);
const navDirty = (screen) => document.querySelector(`.nav-item[data-screen="${screen}"]`).classList.contains('dirty');

describe('settings form', () => {
    it('fills inputs and tester chips', () => {
        settings.init(S());
        expect($('s-bot-token').value).toBe('tok');
        expect(leadChip()).toEqual(['petrov']);
        expect(chipNames()).toEqual(['ivanova']);
        expect(settings.collectForm()).toMatchObject({ chat_id: '1', qa_testers: ['ivanova'], qa_lead: 'petrov' });
    });

    it('adds testers on Enter/comma and ignores duplicates', () => {
        settings.init(S());
        $('testers-input').value = 'a, b,ivanova';
        $('testers-input').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }));
        expect(chipNames()).toEqual(['ivanova', 'a', 'b']);
        expect($('testers-input').value).toBe('');
    });

    it('removes a tester via ✕', () => {
        settings.init(S());
        document.querySelector('#testers-chips .chip-x').click();
        expect(chipNames()).toEqual([]);
        expect(navDirty('team')).toBe(true);
    });

    it('shows QA lead as a chip and hides its input', () => {
        settings.init(S());
        expect(leadChip()).toEqual(['petrov']);
        expect($('s-lead').hidden).toBe(true);
    });

    it('✕ on the lead chip clears it and reveals the input', () => {
        settings.init(S());
        document.querySelector('#lead-chip .chip-x').click();
        expect(leadChip()).toEqual([]);
        expect($('s-lead').hidden).toBe(false);
        expect(settings.collectForm().qa_lead).toBe('');
        expect(navDirty('team')).toBe(true);
    });

    it('sets the lead on Enter and on blur', () => {
        settings.init({ ...S(), qa_lead: '' });
        expect($('s-lead').hidden).toBe(false);
        $('s-lead').value = '  ivanov ';
        $('s-lead').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }));
        expect(leadChip()).toEqual(['ivanov']);
        expect($('s-lead').hidden).toBe(true);
        expect($('s-lead').value).toBe('');
        expect(settings.collectForm().qa_lead).toBe('ivanov');

        document.querySelector('#lead-chip .chip-x').click();
        $('s-lead').value = 'sidorov';
        $('s-lead').dispatchEvent(new Event('blur'));
        expect(leadChip()).toEqual(['sidorov']);
    });

    it('ignores an empty lead entry', () => {
        settings.init({ ...S(), qa_lead: '' });
        $('s-lead').value = '   ';
        $('s-lead').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }));
        expect(leadChip()).toEqual([]);
        expect(settings.collectForm().qa_lead).toBe('');
    });

    it('cancel restores the lead chip', () => {
        settings.init(S());
        document.querySelector('#lead-chip .chip-x').click();
        document.querySelector('[data-action="settings-cancel"]').click();
        expect(leadChip()).toEqual(['petrov']);
        expect($('s-lead').hidden).toBe(true);
    });

    it('marks both settings screens dirty and cancel reverts', () => {
        settings.init(S());
        type('s-chat-id', '2');
        expect(navDirty('connections')).toBe(true);
        expect(navDirty('team')).toBe(true);
        document.querySelector('[data-action="settings-cancel"]').click();
        expect($('s-chat-id').value).toBe('1');
        expect(navDirty('connections')).toBe(false);
    });

    it('save sends the form, clears dirty, shows banner when invalid', async () => {
        mockApi.save_settings.mockResolvedValue({ valid: false });
        settings.init(S());
        type('s-chat-id', '2');
        await settings.save();
        expect(mockApi.save_settings).toHaveBeenCalledWith(expect.objectContaining({ chat_id: '2' }));
        expect(navDirty('connections')).toBe(false);
        expect($('settings-banner').classList.contains('hidden')).toBe(false);
    });
});

describe('connection states', () => {
    it('starts as unknown/off without auto-check', () => {
        settings.init(S());
        expect($('badge-jira').dataset.state).toBe('unknown');
        expect($('badge-jira').textContent).toBe('не проверено');
        expect($('badge-gitlab').dataset.state).toBe('off');
        expect($('badge-gitlab').textContent).toBe('не обязательно');
        expect($('side-conn-telegram').dataset.state).toBe('unknown');
        expect(mockApi.test_telegram).not.toHaveBeenCalled();
    });

    it('successful check → ok; editing a field resets to unknown', async () => {
        mockApi.test_jira.mockResolvedValue({ ok: true, error: '' });
        settings.init(S());
        await settings.testService('jira');
        expect($('badge-jira').dataset.state).toBe('ok');
        expect($('side-conn-jira').dataset.state).toBe('ok');
        type('s-jira-host', 'other');
        expect($('badge-jira').dataset.state).toBe('unknown');
    });

    it('failed check → error with text', async () => {
        mockApi.test_telegram.mockResolvedValue({ ok: false, error: 'Unauthorized' });
        settings.init(S());
        await settings.testService('telegram');
        expect($('badge-telegram').dataset.state).toBe('error');
        expect($('check-telegram').textContent).toContain('Unauthorized');
    });

    it('eye button toggles password visibility', () => {
        settings.init(S());
        document.querySelector('.eye[data-target="s-bot-token"]').click();
        expect($('s-bot-token').type).toBe('text');
    });
});

describe('robustness', () => {
    it('cancel resets checks of edited services', async () => {
        mockApi.test_jira.mockResolvedValue({ ok: true, error: '' });
        settings.init(S());
        type('s-jira-host', 'other');
        await settings.testService('jira');
        expect($('badge-jira').dataset.state).toBe('ok');
        document.querySelector('[data-action="settings-cancel"]').click();
        expect($('badge-jira').dataset.state).toBe('unknown');
    });

    it('save failure shows banner, keeps dirty', async () => {
        mockApi.save_settings.mockRejectedValue(new Error('disk full'));
        settings.init(S());
        type('s-chat-id', '2');
        const res = await settings.save();
        expect(res).toEqual({ valid: false });
        expect($('settings-banner').textContent).toContain('Не удалось сохранить');
        expect(navDirty('connections')).toBe(true);
    });

    it('stale check result is dropped after an edit', async () => {
        let resolve;
        mockApi.test_jira.mockReturnValue(new Promise((r) => (resolve = r)));
        settings.init(S());
        const p = settings.testService('jira');
        type('s-jira-host', 'other');
        resolve({ ok: true, error: '' });
        await p;
        expect($('badge-jira').dataset.state).toBe('unknown');
    });
});
