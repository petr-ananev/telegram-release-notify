import { beforeEach, describe, expect, it, vi } from 'vitest';
import { initModal } from '../js/modal.js';
import * as run from '../js/run.js';
import { state } from '../js/state.js';

const $ = (id) => document.getElementById(id);
const T = (over = {}) => ({
    key: 'DEV-1',
    summary: 'Fix export',
    type: 'Task',
    components: [],
    status: 'In Progress',
    target: 'Testing',
    rule: 'по умолчанию',
    skip_reason: null,
    statuses: [
        { status: 'Review', steps: 1, path: ['In Progress', 'Review'] },
        { status: 'Testing', steps: 2, path: ['In Progress', 'Review', 'Testing'] },
        { status: 'Open', steps: null, path: null },
    ],
    assignee: 'ivanova',
    ...over,
});
const FETCH = (tickets, extra = {}) => ({
    tickets,
    errors: {},
    qa_statuses: ['Testing', 'DEV Ready For Testing'],
    commit_count: 3,
    ...extra,
});
const nav = vi.fn();

function fillManual() {
    $('env').value = 'QA';
    $('release').value = '26.1.0';
    $('rc').value = '7';
    $('commits').value = 'a(DEV-1 x)';
}
async function load(tickets = [T()], extra) {
    mockApi.parse_and_fetch.mockResolvedValue(FETCH(tickets, extra));
    run.init({ ...DEFAULT_SETTINGS }, nav);
    fillManual();
    await run.onFind();
}
const row = (key) => document.querySelector(`.row[data-key="${key}"]`);
const pill = (key) => row(key).querySelector('[data-act="pick"]');
const why = (key) => row(key).querySelector('.why').textContent;
const click = (el, opts = {}) => el.dispatchEvent(new MouseEvent('click', { bubbles: true, ...opts }));
const pick = (status) => document.querySelector(`#status-popover .opt[data-status="${status}"]`).click();

beforeEach(() => nav.mockReset());

describe('input mode', () => {
    it('restores gitlab mode when GitLab is configured, without persisting', () => {
        run.init({ ...DEFAULT_SETTINGS, last_input_mode: 'gitlab', gitlab_ready: true }, nav);
        expect(state.mode).toBe('gitlab');
        expect($('fields-gitlab').classList.contains('hidden')).toBe(false);
        expect($('commits-wrap').classList.contains('hidden')).toBe(true);
        expect(mockApi.set_ui_prefs).not.toHaveBeenCalled();
        expect(mockApi.get_gitlab_tags).toHaveBeenCalled();
    });

    it('falls back to manual when GitLab is not configured', () => {
        run.init({ ...DEFAULT_SETTINGS, last_input_mode: 'gitlab', gitlab_ready: false }, nav);
        expect(state.mode).toBe('manual');
    });

    it('segment click switches and persists the mode', () => {
        run.init({ ...DEFAULT_SETTINGS }, nav);
        document.querySelector('#mode-seg [data-mode="gitlab"]').click();
        expect(state.mode).toBe('gitlab');
        expect(mockApi.set_ui_prefs).toHaveBeenCalledWith({ last_input_mode: 'gitlab' });
    });

    it('loads tags newest first with unparsable last', async () => {
        mockApi.get_gitlab_tags.mockResolvedValue({ tags: ['26.3.0-rc1', 'latest', '26.4.0-rc1'] });
        run.init({ ...DEFAULT_SETTINGS, last_input_mode: 'gitlab', gitlab_ready: true }, nav);
        await vi.waitFor(() =>
            expect([...$('gitlab-tags').children].map((o) => o.value)).toEqual(['26.4.0-rc1', '26.3.0-rc1', 'latest']),
        );
    });
});

describe('find', () => {
    it('validates manual inputs', async () => {
        run.init({ ...DEFAULT_SETTINGS }, nav);
        $('env').value = '';
        await run.onFind();
        expect($('run-banner').classList.contains('hidden')).toBe(false);
        expect(mockApi.parse_and_fetch).not.toHaveBeenCalled();
    });

    it('manual fetch renders the review phase', async () => {
        await load();
        expect(state.phase).toBe('review');
        expect($('run-title').textContent).toBe('26.1.0-rc7');
        expect($('run-meta').textContent).toContain('3 коммита');
        expect($('btn-main').textContent).toBe('Выполнить (1)');
        expect(why('DEV-1')).toBe('по умолчанию');
        expect($('btn-preview').classList.contains('hidden')).toBe(false);
        expect($('btn-preview').classList.contains('tbtn')).toBe(true);
        expect($('btn-preview').textContent).toBe('Превью сообщения');
        expect($('addr-text').textContent).toBe('Release Notify\\Запуск\\QA 26.1.0-rc7');
    });

    it('gitlab fetch parses the tag and shows the previous tag', async () => {
        mockApi.fetch_from_gitlab.mockResolvedValue(FETCH([T()], { from_tag: '26.1.0-rc6', to_tag: '26.1.0-rc7' }));
        run.init({ ...DEFAULT_SETTINGS, last_input_mode: 'gitlab', gitlab_ready: true }, nav);
        $('gitlab-tag').value = '26.1.0-rc7';
        await run.onFind();
        expect(mockApi.fetch_from_gitlab).toHaveBeenCalledWith('26.1.0-rc7');
        expect(state.release).toBe('26.1.0');
        expect(state.rc).toBe('7');
        expect($('run-meta').textContent).toContain('после 26.1.0-rc6');
    });

    it('passes tags with letter components to the backend as-is', async () => {
        mockApi.fetch_from_gitlab.mockResolvedValue(FETCH([T()]));
        run.init({ ...DEFAULT_SETTINGS, last_input_mode: 'gitlab', gitlab_ready: true }, nav);
        $('gitlab-tag').value = '26.3.X-rc1';
        await run.onFind();
        expect(mockApi.fetch_from_gitlab).toHaveBeenCalledWith('26.3.X-rc1');
    });

    it('config error links to the connections screen', async () => {
        mockApi.parse_and_fetch.mockResolvedValue({ error: 'config' });
        run.init({ ...DEFAULT_SETTINGS }, nav);
        fillManual();
        await run.onFind();
        expect($('run-banner').textContent).toContain('Открыть подключения');
        $('banner-open-conn').click();
        expect(nav).toHaveBeenCalledWith('connections');
        expect(state.phase).toBe('input');
        expect($('btn-main').textContent).toBe('Найти тикеты');
    });

    it('shows tickets that failed to load', async () => {
        await load([T()], { errors: { 'DEV-9': 'JIRA 404' } });
        expect(row('DEV-9').textContent).toContain('JIRA 404');
        expect(row('DEV-9').querySelector('input')).toBeNull();
    });
});

describe('rows', () => {
    it('auto-skip shows «не менять» with the reason', async () => {
        await load([T({ skip_reason: 'no_path' })]);
        expect(pill('DEV-1').textContent).toBe('не менять');
        expect(why('DEV-1')).toBe('нет пути в Testing');
        expect(row('DEV-1').querySelector('.who.none')).not.toBeNull();
    });

    it('a ticket already in its QA target keeps the target and still goes to QA', async () => {
        await load([T({ status: 'Testing', skip_reason: 'already' })]);
        expect(pill('DEV-1').textContent).toBe('Testing');
        expect(why('DEV-1')).toBe('уже в Testing');
        expect(row('DEV-1').querySelector('.who').textContent).toBe('ivanova');
    });

    it('avatar follows the effective target, for sub-tasks too', async () => {
        await load([
            T(),
            T({ key: 'DEV-2', assignee: '' }),
            T({ key: 'DEV-3', type: 'Sub-task', assignee: 'petrov' }),
            T({ key: 'DEV-4', type: 'Sub-task', target: 'Closed', assignee: 'petrov' }),
        ]);
        expect(row('DEV-1').querySelector('.who').textContent).toBe('ivanova');
        expect(row('DEV-2').querySelector('.who.warn').textContent).toBe('некому назначить');
        expect(row('DEV-3').querySelector('.who').textContent).toBe('petrov');
        expect(row('DEV-4').querySelector('.who.none').textContent).toBe('не меняется');
    });

    it('unchecking a ticket updates the execute button', async () => {
        await load();
        const cb = row('DEV-1').querySelector('input.cb');
        cb.checked = false;
        cb.dispatchEvent(new Event('change'));
        expect($('btn-main').textContent).toBe('Выполнить (0)');
        expect($('btn-main').disabled).toBe(true);
    });

    it('editing an input after search marks the list stale', async () => {
        await load();
        $('env').dispatchEvent(new Event('input'));
        expect(state.phase).toBe('stale');
        expect($('ticket-list').classList.contains('stale')).toBe(true);
        expect($('btn-main').textContent).toBe('Найти тикеты');
    });

    it('switching the mode after search marks the list stale', async () => {
        await load();
        document.querySelector('#mode-seg [data-mode="gitlab"]').click();
        expect(state.phase).toBe('stale');
    });

    it('preview shows the selected tickets', async () => {
        await load();
        $('btn-preview').click();
        expect($('modal').classList.contains('hidden')).toBe(false);
        expect($('modal-body').textContent).toContain('На QA 26.1.0-rc7');
        expect($('modal-body').textContent).toContain('DEV-1 - Fix export');
    });
});

describe('manual override', () => {
    it('pill opens the picker; a manual pick marks the row', async () => {
        await load();
        pill('DEV-1').click();
        expect($('status-popover').classList.contains('hidden')).toBe(false);
        pick('Review');
        expect(pill('DEV-1').textContent).toBe('Review');
        expect(pill('DEV-1').classList.contains('ovr')).toBe(true);
        expect(why('DEV-1')).toContain('вручную');
        expect(row('DEV-1').querySelector('.who.none')).not.toBeNull();
    });

    it('«сбросить» returns to the rule target', async () => {
        await load();
        pill('DEV-1').click();
        pick('Review');
        row('DEV-1').querySelector('[data-act="reset"]').click();
        expect(pill('DEV-1').textContent).toBe('Testing');
        expect(why('DEV-1')).toBe('по умолчанию');
    });

    it('picking the rule target is not a manual override', async () => {
        await load();
        pill('DEV-1').click();
        pick('Testing');
        expect(pill('DEV-1').classList.contains('ovr')).toBe(false);
    });

    it('«Не менять» from the picker sets null', async () => {
        await load();
        pill('DEV-1').click();
        pick('');
        expect(pill('DEV-1').textContent).toBe('не менять');
        expect(why('DEV-1')).toContain('вручную');
    });
});

describe('selection and bulk actions', () => {
    const three = () => [T(), T({ key: 'DEV-2' }), T({ key: 'DEV-3' })];
    const sum = (key) => row(key).querySelector('.sum');

    it('ctrl-click selects rows and enables the toolbar actions', async () => {
        await load(three());
        expect($('bulk-skip').disabled).toBe(true);
        expect($('bulk-move').disabled).toBe(true);
        click(sum('DEV-1'), { ctrlKey: true });
        click(sum('DEV-2'), { ctrlKey: true });
        expect([...state.selection]).toEqual(['DEV-1', 'DEV-2']);
        expect($('bulk-skip').disabled).toBe(false);
        expect($('bulk-move').disabled).toBe(false);
        expect(row('DEV-1').classList.contains('bsel')).toBe(true);
        expect($('status-text').textContent).toBe('Тикетов: 3 · выделено 2');
    });

    it('shift-click selects a range from the anchor', async () => {
        await load(three());
        click(sum('DEV-1'));
        click(sum('DEV-3'), { shiftKey: true });
        expect([...state.selection]).toEqual(['DEV-1', 'DEV-2', 'DEV-3']);
    });

    it('a plain click selects only that row and fills «Подробно»', async () => {
        await load(three());
        expect($('task-details').textContent).toContain('Выделите тикет');
        click(sum('DEV-1'), { ctrlKey: true });
        click(sum('DEV-2'), { ctrlKey: true });
        click(sum('DEV-3'));
        expect([...state.selection]).toEqual(['DEV-3']);
        const details = $('task-details').textContent;
        expect(details).toContain('DEV-3');
        expect(details).toContain('Правило: по умолчанию');
        expect(details).toContain('Путь: In Progress → Review → Testing');
        expect(details).toContain('Исполнитель: ivanova');
    });

    it('«Подробно» explains skipped and manual tickets', async () => {
        await load([T({ skip_reason: 'no_path' }), T({ key: 'DEV-2' })]);
        click(sum('DEV-1'));
        expect($('task-details').textContent).toContain('нет пути в Testing');
        expect($('task-details').textContent).toContain('Исполнитель: не меняется');
        pill('DEV-2').click();
        pick('Review');
        click(sum('DEV-2'));
        expect($('task-details').textContent).toContain('Цель выбрана вручную');
        expect($('task-details').textContent).toContain('Путь: In Progress → Review');
    });

    it('bulk «Не менять» and «Сбросить к правилам»', async () => {
        await load(three());
        click(sum('DEV-1'), { ctrlKey: true });
        click(sum('DEV-2'), { ctrlKey: true });
        $('bulk-skip').click();
        expect(pill('DEV-1').textContent).toBe('не менять');
        expect(pill('DEV-2').textContent).toBe('не менять');
        expect(pill('DEV-3').textContent).toBe('Testing');
        $('bulk-reset').click();
        expect(pill('DEV-1').textContent).toBe('Testing');
    });

    it('bulk «Перевести в…» offers only common reachable statuses', async () => {
        await load(three());
        click(sum('DEV-1'), { ctrlKey: true });
        click(sum('DEV-2'), { ctrlKey: true });
        $('bulk-move').click();
        const options = [...document.querySelectorAll('#status-popover .opt[data-status]')].map((o) => o.dataset.status);
        expect(options).toEqual(['Review', 'Testing', '']);
        pick('Review');
        expect(pill('DEV-1').textContent).toBe('Review');
        expect(pill('DEV-2').textContent).toBe('Review');
    });

    it('Escape clears the selection', async () => {
        await load(three());
        click(sum('DEV-1'), { ctrlKey: true });
        click(sum('DEV-2'), { ctrlKey: true });
        document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
        expect(state.selection.size).toBe(0);
        expect($('bulk-skip').disabled).toBe(true);
    });
});

describe('execute', () => {
    const OK = { key: 'DEV-1', ok: true, skipped: false, steps: 2, assignee: 'ivanova', detail: '' };
    const OK_RES = {
        results: [OK],
        telegram_ok: true,
        telegram_error: '',
        message: '📋 На QA 26.1.0-rc7:\n\n<a href="https://jira.x/browse/DEV-1">DEV-1 - Fix export</a>',
    };

    it('sends selected keys and only manual overrides', async () => {
        await load([T(), T({ key: 'DEV-2' }), T({ key: 'DEV-3', status: 'Testing', skip_reason: 'already' })]);
        pill('DEV-2').click();
        pick('Review');
        mockApi.execute.mockResolvedValue({ results: [], telegram_ok: true, telegram_error: '', message: '' });
        await run.onExecute();
        expect(mockApi.execute).toHaveBeenCalledWith(['DEV-1', 'DEV-2', 'DEV-3'], 'QA', '26.1.0', '7', { 'DEV-2': 'Review' });
    });

    it('renders results, the telegram banner and locks inputs', async () => {
        await load();
        mockApi.execute.mockResolvedValue(OK_RES);
        await run.onExecute();
        expect(state.phase).toBe('done');
        expect(row('DEV-1').querySelector('.res.ok')).not.toBeNull();
        expect(why('DEV-1')).toBe('назначен ivanova');
        expect($('tg-banner').classList.contains('ok')).toBe(true);
        expect($('btn-main').textContent).toBe('Новый прогон');
        expect($('run-kicker').textContent).toBe('Запуск / результат');
        expect($('env').disabled).toBe(true);
    });

    it('progress callbacks update rows while running', async () => {
        await load();
        let resolve;
        mockApi.execute.mockReturnValue(new Promise((r) => (resolve = r)));
        const pending = run.onExecute();
        expect(state.phase).toBe('running');
        expect($('btn-main').textContent).toBe('Выполняется…');
        run.ticketProgress('DEV-1', 'running');
        expect(row('DEV-1').querySelector('.spinner')).not.toBeNull();
        run.ticketProgress('DEV-1', 'done', OK);
        expect(row('DEV-1').querySelector('.res.ok')).not.toBeNull();
        run.telegramProgress('sending');
        expect($('tg-banner').textContent).toContain('Отправляю');
        resolve(OK_RES);
        await pending;
        expect(state.phase).toBe('done');
    });

    it('a failed ticket can be retried', async () => {
        await load();
        mockApi.execute.mockResolvedValue({
            ...OK_RES,
            results: [{ key: 'DEV-1', ok: false, skipped: false, steps: 0, assignee: null, detail: 'нет пути' }],
        });
        await run.onExecute();
        expect(why('DEV-1')).toContain('нет пути');
        mockApi.retry_ticket.mockResolvedValue(OK);
        row('DEV-1').querySelector('[data-act="retry"]').click();
        await vi.waitFor(() => expect(why('DEV-1')).toBe('назначен ivanova'));
        expect(mockApi.retry_ticket).toHaveBeenCalledWith('DEV-1', 'Testing');
    });

    it('telegram failure offers resend', async () => {
        await load();
        mockApi.execute.mockResolvedValue({ ...OK_RES, telegram_ok: false, telegram_error: 'timeout' });
        await run.onExecute();
        expect($('tg-banner').classList.contains('err')).toBe(true);
        expect($('tg-banner').textContent).toContain('timeout');
        mockApi.resend_telegram.mockResolvedValue({ ok: true, error: '', message: OK_RES.message });
        $('btn-resend').click();
        await vi.waitFor(() => expect($('tg-banner').classList.contains('ok')).toBe(true));
    });

    it('«Показать сообщение» shows the text that was sent', async () => {
        await load();
        mockApi.execute.mockResolvedValue(OK_RES);
        await run.onExecute();
        $('btn-show-msg').click();
        expect($('modal').classList.contains('hidden')).toBe(false);
        expect($('modal-body').textContent).toContain('DEV-1 - Fix export');
    });

    it('busy keeps the review phase with a banner', async () => {
        await load();
        mockApi.execute.mockResolvedValue({ error: 'busy' });
        await run.onExecute();
        expect(state.phase).toBe('review');
        expect($('run-banner').classList.contains('hidden')).toBe(false);
    });

    it('«Новый прогон» clears the list but keeps inputs', async () => {
        await load();
        mockApi.execute.mockResolvedValue(OK_RES);
        await run.onExecute();
        $('btn-main').click();
        expect(state.phase).toBe('input');
        expect($('ticket-list').classList.contains('hidden')).toBe(true);
        expect($('release').value).toBe('26.1.0');
        expect($('run-title').textContent).toBe('Новый релиз');
        expect($('env').disabled).toBe(false);
    });

    it('appendLog writes lines and counts them', () => {
        run.init({ ...DEFAULT_SETTINGS }, nav);
        run.appendLog('a');
        expect($('log').textContent).toBe('a\n');
        expect($('log-count').textContent).toBe('1 строка');
    });
});

describe('review fixes', () => {
    const OKR = { key: 'DEV-1', ok: true, skipped: false, steps: 2, assignee: 'ivanova', detail: '' };
    const FAILR = { key: 'DEV-1', ok: false, skipped: false, steps: 0, assignee: null, detail: 'нет пути' };
    const EXEC = (over = {}) => ({ results: [OKR], telegram_ok: true, telegram_error: '', message: 'msg', ...over });
    const segDisabled = () => [...document.querySelectorAll('#mode-seg [data-mode]')].map((b) => b.disabled);
    const three3 = () => [T(), T({ key: 'DEV-2' }), T({ key: 'DEV-3' })];
    const sumOf = (key) => row(key).querySelector('.sum');

    it('locks inputs while a search is in flight', async () => {
        let resolve;
        mockApi.parse_and_fetch.mockReturnValue(new Promise((r) => (resolve = r)));
        run.init({ ...DEFAULT_SETTINGS }, nav);
        fillManual();
        const pending = run.onFind();
        expect($('env').disabled).toBe(true);
        expect(segDisabled()).toEqual([true, true]);
        resolve(FETCH([T()]));
        await pending;
        expect($('env').disabled).toBe(false);
        expect(segDisabled()).toEqual([false, false]);
        expect(state.phase).toBe('review');
    });

    it('unlocks inputs after a failed search', async () => {
        mockApi.parse_and_fetch.mockResolvedValue({ error: 'config' });
        run.init({ ...DEFAULT_SETTINGS }, nav);
        fillManual();
        await run.onFind();
        expect($('env').disabled).toBe(false);
    });

    it('resend rejection shows the error and re-enables the button', async () => {
        await load();
        mockApi.execute.mockResolvedValue(EXEC({ telegram_ok: false, telegram_error: 'timeout' }));
        await run.onExecute();
        mockApi.resend_telegram.mockRejectedValue(new Error('boom'));
        await run.onResend();
        expect($('tg-banner').classList.contains('err')).toBe(true);
        expect($('tg-banner').textContent).toContain('boom');
        expect($('btn-resend').disabled).toBe(false);
    });

    it('resend busy shows the run banner and leaves telegram state', async () => {
        await load();
        mockApi.execute.mockResolvedValue(EXEC({ telegram_ok: false, telegram_error: 'timeout' }));
        await run.onExecute();
        mockApi.resend_telegram.mockResolvedValue({ error: 'busy' });
        await run.onResend();
        expect($('run-banner').textContent).toBe('Дождись окончания текущей операции.');
        expect($('tg-banner').textContent).toContain('timeout');
        expect($('log').textContent).not.toContain('Снова ошибка');
        expect($('btn-resend').disabled).toBe(false);
    });

    it('resend clears a previous banner', async () => {
        await load();
        mockApi.execute.mockResolvedValue(EXEC({ telegram_ok: false, telegram_error: 'timeout' }));
        await run.onExecute();
        run.showBanner('old');
        mockApi.resend_telegram.mockResolvedValue({ ok: true, error: '', message: 'm' });
        await run.onResend();
        expect($('run-banner').classList.contains('hidden')).toBe(true);
    });

    it('unknown skip reason falls back to the raw reason, escaped', async () => {
        await load([T({ skip_reason: '<weird>' })]);
        expect(why('DEV-1')).toBe('<weird>');
        expect(row('DEV-1').querySelector('.why weird')).toBeNull();
    });

    it('copy log does not throw without or with a failing clipboard', () => {
        run.init({ ...DEFAULT_SETTINGS }, nav);
        const orig = Object.getOwnPropertyDescriptor(navigator, 'clipboard');
        Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true });
        expect(() => $('btn-copy-log').click()).not.toThrow();
        Object.defineProperty(navigator, 'clipboard', {
            value: { writeText: () => Promise.reject(new Error('x')) },
            configurable: true,
        });
        expect(() => $('btn-copy-log').click()).not.toThrow();
        if (orig) Object.defineProperty(navigator, 'clipboard', orig);
        else delete navigator.clipboard;
    });

    it('retry clears a previous banner', async () => {
        await load();
        mockApi.execute.mockResolvedValue(EXEC({ results: [FAILR] }));
        await run.onExecute();
        run.showBanner('old');
        mockApi.retry_ticket.mockResolvedValue(OKR);
        await run.onRetry(state.tickets[0]);
        expect($('run-banner').classList.contains('hidden')).toBe(true);
    });

    it('retry on busy restores the previous result', async () => {
        await load();
        mockApi.execute.mockResolvedValue(EXEC({ results: [FAILR] }));
        await run.onExecute();
        mockApi.retry_ticket.mockResolvedValue({ error: 'busy' });
        await run.onRetry(state.tickets[0]);
        expect(why('DEV-1')).toContain('нет пути');
        expect($('run-banner').classList.contains('hidden')).toBe(false);
    });

    it('Escape closes the modal without clearing the selection', async () => {
        initModal();
        await load(three3());
        click(sumOf('DEV-1'), { ctrlKey: true });
        click(sumOf('DEV-2'), { ctrlKey: true });
        $('btn-preview').click();
        expect($('modal').classList.contains('hidden')).toBe(false);
        document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
        expect($('modal').classList.contains('hidden')).toBe(true);
        expect(state.selection.size).toBe(2);
    });

    it('execute keeps the earlier log and adds a separator', async () => {
        await load();
        run.appendLog('fetch line');
        mockApi.execute.mockResolvedValue({ results: [], telegram_ok: true, telegram_error: '', message: '' });
        await run.onExecute();
        expect($('log').textContent).toContain('fetch line');
        expect($('log').textContent).toContain('── Выполнение ──');
    });

    it('appendLog reveals the log panel', async () => {
        await load();
        expect($('log-panel').classList.contains('hidden')).toBe(true);
        run.appendLog('x');
        expect($('log-panel').classList.contains('hidden')).toBe(false);
    });

    it('setMode survives a set_ui_prefs rejection', async () => {
        await load();
        mockApi.set_ui_prefs.mockRejectedValue(new Error('bridge'));
        const err = vi.spyOn(console, 'error').mockImplementation(() => {});
        run.setMode('gitlab');
        await new Promise((r) => setTimeout(r, 0));
        expect(document.querySelector('#mode-seg .on').dataset.mode).toBe('gitlab');
        expect(err).toHaveBeenCalled();
        err.mockRestore();
    });

    it('meta uses correct plurals', async () => {
        await load([T()], { commit_count: 1 });
        expect($('run-meta').textContent).toContain('1 коммит ·');
        expect($('run-meta').textContent).toContain('1 тикет');
        await load([T(), T({ key: 'DEV-2' })], { commit_count: 5 });
        expect($('run-meta').textContent).toContain('5 коммитов · 2 тикета');
    });

    it('execute rejection: done, aborted meta, red banner without resend', async () => {
        await load();
        mockApi.execute.mockRejectedValue(new Error('crash'));
        await run.onExecute();
        expect(state.phase).toBe('done');
        expect($('run-meta').textContent).toContain('выполнение прервано');
        expect($('run-meta').textContent).not.toContain('0 из 0');
        expect($('tg-banner').classList.contains('err')).toBe(true);
        expect($('btn-resend')).toBeNull();
    });

    it('error rows are not selectable and skipped by shift range', async () => {
        await load(three3(), { errors: { 'DEV-9': 'JIRA 404' } });
        click(sumOf('DEV-9'), { ctrlKey: true });
        expect(state.selection.size).toBe(0);
        click(sumOf('DEV-1'));
        click(sumOf('DEV-3'), { shiftKey: true });
        expect([...state.selection]).toEqual(['DEV-1', 'DEV-2', 'DEV-3']);
    });

    it('unchecked rows are still selectable', async () => {
        await load(three3());
        const cb = row('DEV-1').querySelector('input.cb');
        cb.checked = false;
        cb.dispatchEvent(new Event('change'));
        click(sumOf('DEV-1'), { ctrlKey: true });
        expect(state.selection.has('DEV-1')).toBe(true);
    });

    it('ctrl toggles a selected row off; metaKey selects', async () => {
        await load(three3());
        click(sumOf('DEV-1'), { ctrlKey: true });
        click(sumOf('DEV-1'), { ctrlKey: true });
        expect(state.selection.size).toBe(0);
        click(sumOf('DEV-2'), { metaKey: true });
        expect(state.selection.has('DEV-2')).toBe(true);
    });

    it('bulk actions are disabled after execute', async () => {
        await load(three3());
        click(sumOf('DEV-1'), { ctrlKey: true });
        click(sumOf('DEV-2'), { ctrlKey: true });
        mockApi.execute.mockResolvedValue(EXEC());
        await run.onExecute();
        expect($('bulk-skip').disabled).toBe(true);
        expect($('bulk-move').disabled).toBe(true);
    });

    it('status bar: progress while running, a summary when done', async () => {
        await load(three3());
        let resolve;
        mockApi.execute.mockReturnValue(new Promise((r) => (resolve = r)));
        const pending = run.onExecute();
        run.ticketProgress('DEV-1', 'done', OKR);
        expect($('status-text').textContent).toBe('Выполнено 1 из 3');
        expect($('status-prog').classList.contains('hidden')).toBe(false);
        expect($('status-prog').querySelector('i').style.width).toBe('33%');
        resolve(EXEC());
        await pending;
        expect($('status-prog').classList.contains('hidden')).toBe(true);
        expect($('status-text').textContent).toBe('Готово: 1 из 1 без ошибок');
    });

    it('«Задачи» and «Назад» follow the phase', async () => {
        const tasks = () => [...$('task-actions').querySelectorAll('.task')].map((t) => t.textContent);
        run.init({ ...DEFAULT_SETTINGS }, nav);
        expect(tasks()).toEqual(['Найти тикеты']);
        expect($('btn-back').classList.contains('hidden')).toBe(true);
        await load(three3());
        expect(tasks()).toEqual(['Выполнить для отмеченных (3)', 'Показать сообщение']);
        click(sumOf('DEV-1'));
        expect(tasks()).toContain('Снять выделение');
        mockApi.execute.mockResolvedValue(EXEC());
        await run.onExecute();
        expect(tasks()).toEqual(['Новый прогон', 'Показать сообщение']);
        expect($('btn-back').classList.contains('hidden')).toBe(false);
        $('btn-back').click();
        expect(state.phase).toBe('input');
    });

    it('stale disables the checkbox and the pill', async () => {
        await load();
        $('env').dispatchEvent(new Event('input'));
        expect(row('DEV-1').querySelector('input.cb').disabled).toBe(true);
        expect(pill('DEV-1').disabled).toBe(true);
    });

    it('«Новый прогон» keeps gitlab mode', async () => {
        mockApi.fetch_from_gitlab.mockResolvedValue(FETCH([T()]));
        run.init({ ...DEFAULT_SETTINGS, last_input_mode: 'gitlab', gitlab_ready: true }, nav);
        $('gitlab-env').value = 'QA';
        $('gitlab-tag').value = '26.1.0-rc7';
        await run.onFind();
        mockApi.execute.mockResolvedValue(EXEC());
        await run.onExecute();
        $('btn-main').click();
        expect(state.mode).toBe('gitlab');
        expect($('fields-gitlab').classList.contains('hidden')).toBe(false);
    });

    it.each([['gitlab_config'], ['jira_connect']])('%s banner links to connections', async (error) => {
        mockApi.parse_and_fetch.mockResolvedValue({ error, detail: 'x' });
        run.init({ ...DEFAULT_SETTINGS }, nav);
        fillManual();
        await run.onFind();
        expect($('run-banner').textContent).toContain('Открыть подключения');
        $('banner-open-conn').click();
        expect(nav).toHaveBeenCalledWith('connections');
    });
});

describe('ticket links', () => {
    const URL = { browse_url: 'https://jira.x/browse/' };

    it('key links to the JIRA issue in a new window', async () => {
        await load([T()], URL);
        const a = row('DEV-1').querySelector('a.k');
        expect(a.getAttribute('href')).toBe('https://jira.x/browse/DEV-1');
        expect(a.target).toBe('_blank');
        expect(a.rel).toContain('noopener');
    });

    it('clicking the key does not select the row', async () => {
        await load([T()], URL);
        const a = row('DEV-1').querySelector('a.k');
        a.addEventListener('click', (e) => e.preventDefault()); // jsdom не навигирует
        click(a, { ctrlKey: true });
        expect(row('DEV-1').classList.contains('bsel')).toBe(false);
    });

    it('error rows link too', async () => {
        await load([T()], { ...URL, errors: { 'DEV-9': 'JIRA 404' } });
        expect(row('DEV-9').querySelector('a.k').getAttribute('href')).toBe('https://jira.x/browse/DEV-9');
    });

    it('plain key without browse_url', async () => {
        await load([T()]);
        expect(row('DEV-1').querySelector('a.k')).toBeNull();
        expect(row('DEV-1').querySelector('.k').textContent).toBe('DEV-1');
    });
});

describe('ticket columns', () => {
    const handles = () => [...document.querySelectorAll('#ticket-list .row.head .rz')];
    const cols = () => $('ticket-list').style.getPropertyValue('--cols');
    const fire = (target, type, clientX) => target.dispatchEvent(new MouseEvent(type, { bubbles: true, clientX }));

    it('renders a header with resize handles between every pair of columns', async () => {
        await load();
        const head = document.querySelector('#ticket-list .row.head');
        expect(head.textContent).toContain('Ключ');
        expect(head.textContent).toContain('Задача');
        expect(head.textContent).toContain('Статус → цель');
        expect(head.textContent).toContain('Правило');
        expect(handles().map((h) => `${h.dataset.l}|${h.dataset.r}`)).toEqual(['key|task', 'task|flow', 'flow|why']);
    });

    it('applies saved widths from settings', async () => {
        mockApi.parse_and_fetch.mockResolvedValue(FETCH([T()]));
        run.init({ ...DEFAULT_SETTINGS, ticket_columns: { key: 0.25, task: 0.25, flow: 0.25, why: 0.25 } }, nav);
        fillManual();
        await run.onFind();
        expect(cols()).toBe('18px minmax(0, 0.25fr) minmax(0, 0.25fr) minmax(0, 0.25fr) 128px minmax(0, 0.25fr)');
    });

    it('dragging a border resizes the neighbours and persists on release', async () => {
        mockApi.parse_and_fetch.mockResolvedValue(FETCH([T()]));
        run.init({ ...DEFAULT_SETTINGS, ticket_columns: { key: 0.25, task: 0.25, flow: 0.25, why: 0.25 } }, nav);
        fillManual();
        await run.onFind();
        Object.defineProperty($('ticket-list'), 'clientWidth', { value: 1000, configurable: true });
        const h = handles()[0];
        fire(h, 'pointerdown', 100);
        fire(window, 'pointermove', 186);
        fire(window, 'pointerup', 186);
        const saved = mockApi.set_ui_prefs.mock.calls.at(-1)[0].ticket_columns;
        expect(saved.key).toBeGreaterThan(0.25);
        expect(saved.task).toBeLessThan(0.25);
        expect(saved.flow).toBe(0.25);
        expect(cols()).toContain(`minmax(0, ${saved.key}fr)`);
    });

    it('double-click on a border restores default widths', async () => {
        mockApi.parse_and_fetch.mockResolvedValue(FETCH([T()]));
        run.init({ ...DEFAULT_SETTINGS, ticket_columns: { key: 0.25, task: 0.25, flow: 0.25, why: 0.25 } }, nav);
        fillManual();
        await run.onFind();
        handles()[1].dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
        expect(cols()).not.toContain('0.25fr');
        expect(mockApi.set_ui_prefs).toHaveBeenCalledWith({ ticket_columns: expect.objectContaining({ key: expect.any(Number) }) });
    });

    it('task cell shows summary with type and components on a second line', async () => {
        await load([T({ type: 'Sub-task', components: ['Talys.SDE.BackEnd'] })]);
        const sum = row('DEV-1').querySelector('.sum');
        expect(sum.querySelector('.s').textContent).toBe('Fix export');
        expect(sum.querySelector('.s').title).toBe('Fix export');
        expect(sum.querySelector('.t').textContent).toBe('Sub-task · Talys.SDE.BackEnd');
    });
});

describe('rules integration', () => {
    it('shows rule names and rule_keep reasons', async () => {
        await load([T({ rule: 'Лишние BE/FE-сабтаски' }), T({ key: 'DEV-2', target: null, rule: 'Не трогать', skip_reason: 'rule_keep' }), T({ key: 'DEV-3', target: null, rule: 'по умолчанию', skip_reason: 'rule_keep' })]);
        expect(why('DEV-1')).toBe('правило: Лишние BE/FE-сабтаски');
        expect(why('DEV-2')).toBe('правило «Не трогать»: не менять');
        expect(why('DEV-3')).toBe('по умолчанию: не менять');
        expect(pill('DEV-2').textContent).toBe('не менять');
    });

    it('applyRetarget updates targets and keeps manual overrides', async () => {
        await load([T(), T({ key: 'DEV-2' })]);
        pill('DEV-2').click();
        pick('Review');
        run.applyRetarget([
            { key: 'DEV-1', target: 'Review', rule: 'Новое', skip_reason: null },
            { key: 'DEV-2', target: null, rule: 'keep', skip_reason: 'rule_keep' },
            { key: 'DEV-404', target: 'Testing', rule: 'x', skip_reason: null },
        ]);
        expect(pill('DEV-1').textContent).toBe('Review');
        expect(why('DEV-1')).toBe('правило: Новое');
        expect(pill('DEV-2').textContent).toBe('Review');
        expect(why('DEV-2')).toContain('вручную');
    });

    it('applyRetarget drops an override that now equals the rule target', async () => {
        await load([T()]);
        pill('DEV-1').click();
        pick('Review');
        run.applyRetarget([{ key: 'DEV-1', target: 'Review', rule: 'Новое', skip_reason: null }]);
        expect(why('DEV-1')).toBe('правило: Новое');
    });

    it('applyRetarget does nothing after execution', async () => {
        await load([T()]);
        state.phase = 'done';
        run.applyRetarget([{ key: 'DEV-1', target: 'Review', rule: 'Новое', skip_reason: null }]);
        expect(state.tickets[0].target).toBe('Testing');
    });
});
