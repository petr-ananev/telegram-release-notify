import { beforeEach, describe, expect, it, vi } from 'vitest';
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
        expect($('run-meta').textContent).toContain('3 коммитов');
        expect($('btn-main').textContent).toBe('Выполнить · 1 →');
        expect(why('DEV-1')).toBe('по умолчанию');
        expect($('btn-preview').classList.contains('hidden')).toBe(false);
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
        await load([T({ status: 'Testing', skip_reason: 'already' })]);
        expect(pill('DEV-1').textContent).toBe('не менять');
        expect(why('DEV-1')).toBe('уже в Testing');
        expect(row('DEV-1').querySelector('.av.none')).not.toBeNull();
    });

    it('avatar follows the effective target', async () => {
        await load([T(), T({ key: 'DEV-2', assignee: '' }), T({ key: 'DEV-3', type: 'Sub-task', assignee: '' })]);
        expect(row('DEV-1').querySelector('.av').textContent).toBe('IV');
        expect(row('DEV-2').querySelector('.av.warn')).not.toBeNull();
        expect(row('DEV-3').querySelector('.av.none')).not.toBeNull();
    });

    it('unchecking a ticket updates the execute button', async () => {
        await load();
        const cb = row('DEV-1').querySelector('input.cb');
        cb.checked = false;
        cb.dispatchEvent(new Event('change'));
        expect($('btn-main').textContent).toBe('Выполнить · 0 →');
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

// OVERRIDE-TESTS

// EXECUTE-TESTS
