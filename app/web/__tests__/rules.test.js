import { afterEach, describe, expect, it, vi } from 'vitest';
import * as rules from '../js/rules.js';

const $ = (id) => document.getElementById(id);
const clone = (x) => JSON.parse(JSON.stringify(x));
const RULESET = {
    version: 1,
    rules: [
        {
            name: 'Лишние BE/FE',
            enabled: true,
            conditions: [
                { field: 'issuetype', label: 'Тип задачи', op: 'in', values: ['Sub-task'] },
                { field: 'components', label: 'Компонент', op: 'in', values: ['BE'] },
            ],
            target: 'Testing',
        },
        { name: 'Баги', enabled: true, conditions: [{ field: 'issuetype', label: 'Тип задачи', op: 'in', values: ['Bug'] }], target: 'DEV Ready For Testing' },
    ],
    default: 'Testing',
    qa_statuses: ['Testing'],
};
const DEFAULTS = { version: 1, rules: [{ name: 'Стандарт', enabled: true, conditions: [], target: 'Closed' }], default: 'Testing', qa_statuses: ['Testing'] };
const CATALOG = [
    { id: 'issuetype', name: 'Тип задачи', kind: 'list', values: ['Bug', 'Sub-task', 'Task'], group: 'frequent' },
    { id: 'components', name: 'Компонент', kind: 'list', values: ['BE', 'FE', 'Engine'], group: 'frequent' },
    { id: '@subtask_order', name: 'Порядок сабтаски', kind: 'computed', values: ['first', 'not_first'], group: 'computed' },
];
const DATA = (over = {}) => ({
    ruleset: clone(RULESET),
    defaults: clone(DEFAULTS),
    statuses: ['Closed', 'DEV Ready For Testing', 'Testing'],
    catalog: CATALOG,
    fields_fetched_at: '2026-12-04T11:40',
    has_search: true,
    ...over,
});

const cards = () => [...document.querySelectorAll('#rules-list .rule-card[data-i]')];
const names = () => cards().map((c) => c.querySelector('.rule-name').value);
const chips = (i) => [...cards()[i].querySelectorAll('.cond')].map((c) => c.textContent);
const pop = () => document.getElementById('rule-popover');
const popOpen = () => !!pop() && !pop().classList.contains('hidden');
const navDirty = () => document.querySelector('.nav-item[data-screen="rules"]').classList.contains('dirty');
const flush = () => new Promise((r) => setTimeout(r, 0));

async function boot(over, opts) {
    mockApi.get_rules.mockResolvedValue(DATA(over));
    mockApi.preview_rules.mockResolvedValue({ rows: [] });
    await rules.init(opts);
}

afterEach(() => vi.useRealTimers());

describe('rules screen', () => {
    it('opening the screen recomputes «Как сработает» for the latest search', async () => {
        await boot();
        await flush();
        expect(mockApi.preview_rules).toHaveBeenCalledTimes(1);
        mockApi.preview_rules.mockResolvedValue({
            rows: [{ key: 'DEV-7', type: 'Bug', components: [], order: '', rule: 'Баги', target: 'Testing', skip_reason: null }],
        });
        rules.onShow();
        await flush();
        await flush();
        expect(mockApi.preview_rules).toHaveBeenCalledTimes(2);
        expect(document.querySelector('#rules-preview .pv-row[data-key="DEV-7"]')).not.toBeNull();
    });

    it('onShow before init is harmless', () => {
        expect(() => rules.onShow()).not.toThrow();
    });

    it('renders cards, the else card, QA chips and field info', async () => {
        await boot();
        expect(names()).toEqual(['Лишние BE/FE', 'Баги']);
        expect(chips(0)).toEqual(['Тип задачи ∈ Sub-task', 'Компонент ∈ BE']);
        expect(cards()[0].querySelector('[data-act="target"]').textContent).toBe('Testing');
        expect(document.querySelector('.rule-else [data-act="default-target"]').textContent).toBe('Testing');
        expect([...document.querySelectorAll('#rules-qa .rule-qa')].map((c) => c.dataset.s)).toEqual(['Testing']);
        expect($('rules-fields-info').textContent).toContain('04.12, 11:40');
        expect(navDirty()).toBe(false);
    });

    it('toggle marks dirty, cancel restores', async () => {
        await boot();
        cards()[1].querySelector('[data-act="toggle"]').click();
        expect(cards()[1].classList.contains('off')).toBe(true);
        expect(navDirty()).toBe(true);
        document.querySelector('[data-action="rules-cancel"]').click();
        expect(cards()[1].classList.contains('off')).toBe(false);
        expect(navDirty()).toBe(false);
    });

    it('rename, delete and add rule', async () => {
        await boot();
        const input = cards()[0].querySelector('.rule-name');
        input.value = 'BE/FE';
        input.dispatchEvent(new Event('input'));
        expect(rules.getDraft().rules[0].name).toBe('BE/FE');
        cards()[1].querySelector('[data-act="delete"]').click();
        expect(names()).toEqual(['BE/FE']);
        $('btn-rule-add').click();
        expect(names()).toEqual(['BE/FE', 'Новое правило']);
        expect(cards()[1].querySelector('.rule-warn')).not.toBeNull();
        expect(popOpen()).toBe(true); // сразу выбор поля
        expect(pop().querySelector('.rp-search').placeholder).toBe('Поле JIRA…');
    });

    it('edits a condition through the popover', async () => {
        await boot();
        cards()[0].querySelectorAll('.cond')[1].click();
        expect(popOpen()).toBe(true);
        pop().querySelector('.rp-opt[data-v="Engine"]').click();
        pop().querySelector('[data-act="done"]').click();
        expect(chips(0)[1]).toBe('Компонент ∈ BE, Engine');
        expect(navDirty()).toBe(true);
    });

    it('adds a computed condition with a default value', async () => {
        await boot();
        cards()[1].querySelector('[data-act="add-cond"]').click();
        pop().querySelector('.rp-opt[data-id="@subtask_order"]').click();
        expect(chips(1)).toEqual(['Тип задачи ∈ Bug', 'Порядок сабтаски = не первая']);
        expect(popOpen()).toBe(true); // редактор нового условия
    });

    it('changes the rule target and the default', async () => {
        await boot();
        cards()[0].querySelector('[data-act="target"]').click();
        [...pop().querySelectorAll('.rp-opt')].find((o) => o.textContent.includes('Closed')).click();
        expect(cards()[0].querySelector('[data-act="target"]').textContent).toBe('Closed');
        document.querySelector('[data-act="default-target"]').click();
        [...pop().querySelectorAll('.rp-opt')].find((o) => o.textContent.includes('Не менять')).click();
        expect(rules.getDraft().default).toBeNull();
        expect(document.querySelector('[data-act="default-target"]').classList.contains('keep')).toBe(true);
    });

    it('Alt+ArrowDown moves a rule down', async () => {
        await boot();
        cards()[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', altKey: true, bubbles: true }));
        expect(names()).toEqual(['Баги', 'Лишние BE/FE']);
    });

    it('QA statuses: remove and add', async () => {
        await boot();
        document.querySelector('#rules-qa .rule-qa .chip-x').click();
        expect(rules.getDraft().qa_statuses).toEqual([]);
        $('btn-qa-add').click();
        [...pop().querySelectorAll('.rp-opt')].find((o) => o.textContent.includes('Closed')).click();
        expect(rules.getDraft().qa_statuses).toEqual(['Closed']);
    });

    it('save shows validation errors, then saves and reports tickets', async () => {
        const onSaved = vi.fn();
        await boot({}, { onSaved });
        cards()[1].querySelector('[data-act="toggle"]').click();
        mockApi.save_rules.mockResolvedValueOnce({ ok: false, errors: ['Правило 1: пустое название'] });
        await rules.save();
        expect($('rules-banner').classList.contains('hidden')).toBe(false);
        expect($('rules-banner').textContent).toContain('Правило 1');
        expect(onSaved).not.toHaveBeenCalled();
        mockApi.save_rules.mockResolvedValueOnce({ ok: true, tickets: [{ key: 'DEV-1', target: 'Closed', rule: 'Баги', skip_reason: null }] });
        await rules.save();
        expect(onSaved).toHaveBeenCalledWith([{ key: 'DEV-1', target: 'Closed', rule: 'Баги', skip_reason: null }]);
        expect(navDirty()).toBe(false);
        expect($('rules-banner').classList.contains('hidden')).toBe(true);
        expect(mockApi.save_rules.mock.calls.at(-1)[0].rules[1].enabled).toBe(false);
    });

    it('preview is debounced and rendered', async () => {
        vi.useFakeTimers();
        mockApi.get_rules.mockResolvedValue(DATA());
        mockApi.preview_rules.mockResolvedValue({
            rows: [{ key: 'DEV-11', type: 'Sub-task', components: ['BE'], order: '2 из 2', rule: 'Лишние BE/FE', target: 'Testing', skip_reason: null }],
        });
        await rules.init();
        await vi.advanceTimersByTimeAsync(0);
        expect(mockApi.preview_rules).toHaveBeenCalledTimes(1);
        for (let n = 0; n < 3; n++) cards()[1].querySelector('[data-act="toggle"]').click();
        await vi.advanceTimersByTimeAsync(299);
        expect(mockApi.preview_rules).toHaveBeenCalledTimes(1);
        await vi.advanceTimersByTimeAsync(1);
        expect(mockApi.preview_rules).toHaveBeenCalledTimes(2);
        const row = document.querySelector('#rules-preview .pv-row[data-key="DEV-11"]');
        expect(row.textContent).toContain('BE · 2 из 2');
        expect(row.textContent).toContain('Лишние BE/FE');
    });

    it('preview shows the target for tickets already there, «не менять» for other skips', async () => {
        vi.useFakeTimers();
        mockApi.get_rules.mockResolvedValue(DATA());
        mockApi.preview_rules.mockResolvedValue({
            rows: [
                { key: 'DEV-1', type: 'Bug', components: [], order: '', rule: 'Баги', target: 'Testing', skip_reason: 'already' },
                { key: 'DEV-2', type: 'Bug', components: [], order: '', rule: 'Баги', target: 'Testing', skip_reason: 'no_path' },
            ],
        });
        await rules.init();
        await vi.advanceTimersByTimeAsync(0);
        const pillOf = (key) => document.querySelector(`#rules-preview .pv-row[data-key="${key}"] .pill-b`);
        expect(pillOf('DEV-1').textContent).toBe('Testing');
        expect(pillOf('DEV-1').classList.contains('skip')).toBe(false);
        expect(pillOf('DEV-2').textContent).toBe('не менять');
        expect(pillOf('DEV-2').classList.contains('skip')).toBe(true);
    });

    it('preview without a search shows a hint; preview errors go to the banner', async () => {
        await boot();
        await flush();
        expect($('rules-preview').textContent).toContain('Найди тикеты');
        mockApi.preview_rules.mockResolvedValue({ errors: ['Иначе: неизвестный статус'] });
        vi.useFakeTimers();
        cards()[0].querySelector('[data-act="toggle"]').click();
        await vi.advanceTimersByTimeAsync(300);
        expect($('rules-banner').textContent).toContain('Иначе');
    });

    it('import replaces the draft, reset restores defaults', async () => {
        await boot();
        mockApi.import_rules.mockResolvedValueOnce({ ruleset: clone(DEFAULTS) });
        $('btn-rules-import').click();
        await flush();
        expect(names()).toEqual(['Стандарт']);
        expect(navDirty()).toBe(true);
        mockApi.import_rules.mockResolvedValueOnce({ error: 'Нет поля «rules»' });
        $('btn-rules-import').click();
        await flush();
        expect($('rules-banner').textContent).toContain('Импорт не удался');
        document.querySelector('[data-action="rules-cancel"]').click();
        document.querySelector('[data-action="rules-reset"]').click();
        expect(names()).toEqual(['Стандарт']);
    });

    it('refresh fields: needs a search, then updates the catalog', async () => {
        await boot();
        mockApi.refresh_jira_fields.mockResolvedValueOnce({ error: 'no_search' });
        $('btn-fields-refresh').click();
        await flush();
        expect($('rules-banner').textContent).toContain('Сначала найди тикеты');
        mockApi.refresh_jira_fields.mockResolvedValueOnce({ ok: true, catalog: CATALOG, fields_fetched_at: '2026-12-05T09:05' });
        $('btn-fields-refresh').click();
        await flush();
        expect($('rules-fields-info').textContent).toContain('05.12, 09:05');
    });

    it('export sends the current draft', async () => {
        await boot();
        $('btn-rules-export').click();
        expect(mockApi.export_rules).toHaveBeenCalledWith(expect.objectContaining({ default: 'Testing' }));
    });
});
