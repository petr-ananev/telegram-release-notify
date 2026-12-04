import { describe, expect, it, vi } from 'vitest';
import { closeRulePopover, isRulePopoverOpen, openCondition, openFieldPicker, openList } from '../js/rule-popover.js';

const pop = () => document.getElementById('rule-popover');
const q = (sel) => pop().querySelector(sel);
const qa = (sel) => [...pop().querySelectorAll(sel)];
const anchor = () => {
    const b = document.createElement('button');
    document.body.appendChild(b);
    return b;
};
const typeIn = (el, value) => {
    el.value = value;
    el.dispatchEvent(new Event('input', { bubbles: true }));
};
const key = (el, k) => el.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true }));

const COMPONENTS = { id: 'components', name: 'Компонент', kind: 'list', multi: true, values: ['Talys.SDE.BackEnd', 'Talys.SDE.FrontEnd', 'Talys.SDE.Engine'], group: 'frequent' };
const LABELS = { id: 'labels', name: 'Метки', kind: 'list', multi: true, values: null, group: 'frequent' };
const ORDER = { id: '@subtask_order', name: 'Порядок сабтаски', kind: 'computed', values: ['first', 'not_first'], group: 'computed' };
const SUMMARY = { id: 'summary', name: 'Summary', kind: 'text', values: null, group: 'project' };
const POINTS = { id: 'cf_1', name: 'Story Points', kind: 'unsupported', values: null, group: 'project' };

describe('openList', () => {
    it('picks a value and closes', () => {
        const onPick = vi.fn();
        openList(anchor(), { title: 'Статус', options: [{ value: 'Testing', label: 'Testing' }, { value: null, label: 'Не менять', sel: true }], onPick });
        expect(isRulePopoverOpen()).toBe(true);
        expect(q('.rp-opt.sel').textContent).toContain('Не менять');
        qa('.rp-opt')[0].click();
        expect(onPick).toHaveBeenCalledWith('Testing');
        expect(isRulePopoverOpen()).toBe(false);
    });

    it('Esc closes', () => {
        openList(anchor(), { title: 't', options: [{ value: 'a', label: 'a' }], onPick: () => {} });
        key(document, 'Escape');
        expect(isRulePopoverOpen()).toBe(false);
    });
});

describe('openFieldPicker', () => {
    it('groups fields, filters by search and ignores unsupported', () => {
        const onPick = vi.fn();
        openFieldPicker(anchor(), { catalog: [COMPONENTS, LABELS, ORDER, SUMMARY, POINTS], onPick });
        expect(qa('.rp-grp').map((g) => g.textContent)).toEqual(['частые', 'вычисляемые', 'все поля проекта']);
        typeIn(q('.rp-search'), 'sum');
        expect(qa('.rp-opt').map((o) => o.dataset.id)).toEqual(['summary']);
        typeIn(q('.rp-search'), '');
        q('.rp-opt[data-id="cf_1"]').click();
        expect(onPick).not.toHaveBeenCalled();
        q('.rp-opt[data-id="components"]').click();
        expect(onPick).toHaveBeenCalledWith(COMPONENTS);
        expect(isRulePopoverOpen()).toBe(false);
    });
});

describe('openCondition', () => {
    it('toggles values from the list and applies', () => {
        const onApply = vi.fn();
        openCondition(anchor(), { cond: { field: 'components', label: 'Компонент', op: 'in', values: ['Talys.SDE.BackEnd'] }, field: COMPONENTS, onApply, onDelete: () => {}, onChangeField: () => {} });
        expect(q('.rp-opt.on').textContent).toContain('Talys.SDE.BackEnd');
        expect(qa('.rp-opt')[0].dataset.v).toBe('Talys.SDE.BackEnd'); // отмеченные первыми
        typeIn(q('.rp-search'), 'front');
        expect(qa('.rp-opt').length).toBe(1);
        qa('.rp-opt')[0].click();
        q('[data-act="done"]').click();
        expect(onApply).toHaveBeenCalledWith({ field: 'components', label: 'Компонент', op: 'in', values: ['Talys.SDE.BackEnd', 'Talys.SDE.FrontEnd'] });
        expect(isRulePopoverOpen()).toBe(false);
    });

    it('empty operator hides values', () => {
        const onApply = vi.fn();
        openCondition(anchor(), { cond: { field: 'components', label: 'Компонент', op: 'in', values: ['A'] }, field: COMPONENTS, onApply, onDelete: () => {}, onChangeField: () => {} });
        q('.rp-ops [data-op="empty"]').click();
        expect(q('.rp-values').children.length).toBe(0);
        q('[data-act="done"]').click();
        expect(onApply).toHaveBeenCalledWith({ field: 'components', label: 'Компонент', op: 'empty', values: [] });
    });

    it('free input adds chips on Enter and removes with ✕', () => {
        const onApply = vi.fn();
        openCondition(anchor(), { cond: { field: 'labels', label: 'Метки', op: 'in', values: [] }, field: LABELS, onApply, onDelete: () => {}, onChangeField: () => {} });
        const input = q('.rp-chip-input');
        input.value = 'hotfix, urgent';
        key(input, 'Enter');
        expect(qa('.rp-chip').map((c) => c.dataset.v)).toEqual(['hotfix', 'urgent']);
        q('.rp-chip[data-v="hotfix"] .rp-x').click();
        q('[data-act="done"]').click();
        expect(onApply).toHaveBeenCalledWith(expect.objectContaining({ values: ['urgent'] }));
    });

    it('text field uses contains with a single value', () => {
        const onApply = vi.fn();
        openCondition(anchor(), { cond: { field: 'summary', label: 'Summary', op: 'contains', values: [] }, field: SUMMARY, onApply, onDelete: () => {}, onChangeField: () => {} });
        typeIn(q('.rp-text'), '  hotfix ');
        q('[data-act="done"]').click();
        expect(onApply).toHaveBeenCalledWith({ field: 'summary', label: 'Summary', op: 'contains', values: ['hotfix'] });
    });

    it('subtask order is a single choice', () => {
        const onApply = vi.fn();
        openCondition(anchor(), { cond: { field: '@subtask_order', label: 'Порядок сабтаски', op: 'is', values: ['not_first'] }, field: ORDER, onApply, onDelete: () => {}, onChangeField: () => {} });
        q('.rp-opt[data-v="first"]').click();
        expect(qa('.rp-opt.on').map((o) => o.dataset.v)).toEqual(['first']);
        q('[data-act="done"]').click();
        expect(onApply).toHaveBeenCalledWith(expect.objectContaining({ values: ['first'] }));
    });

    it('delete and change field callbacks', () => {
        const onDelete = vi.fn();
        const onChangeField = vi.fn();
        openCondition(anchor(), { cond: { field: 'components', label: 'Компонент', op: 'in', values: [] }, field: COMPONENTS, onApply: () => {}, onDelete, onChangeField });
        q('[data-act="field"]').click();
        expect(onChangeField).toHaveBeenCalled();
        openCondition(anchor(), { cond: { field: 'components', label: 'Компонент', op: 'in', values: [] }, field: COMPONENTS, onApply: () => {}, onDelete, onChangeField });
        q('[data-act="delete"]').click();
        expect(onDelete).toHaveBeenCalled();
        expect(isRulePopoverOpen()).toBe(false);
    });

    it('outside mousedown closes', () => {
        openCondition(anchor(), { cond: { field: 'components', label: 'Компонент', op: 'in', values: [] }, field: COMPONENTS, onApply: () => {}, onDelete: () => {}, onChangeField: () => {} });
        document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
        expect(isRulePopoverOpen()).toBe(false);
        closeRulePopover();
    });
});
