import { describe, expect, it } from 'vitest';
import * as m from '../js/rules-model.js';

describe('rules model', () => {
    it('operators depend on field kind', () => {
        expect(m.opsFor('list').map((o) => o.op)).toEqual(['in', 'not_in', 'empty', 'not_empty']);
        expect(m.opsFor('text').map((o) => o.op)).toEqual(['contains', 'empty', 'not_empty']);
        expect(m.opsFor('computed').map((o) => o.op)).toEqual(['is']);
        expect(m.opsFor('unsupported')).toEqual([]);
    });

    it('needsValues', () => {
        expect(m.needsValues('in')).toBe(true);
        expect(m.needsValues('contains')).toBe(true);
        expect(m.needsValues('is')).toBe(true);
        expect(m.needsValues('empty')).toBe(false);
    });

    it('condParts renders label, symbol and values', () => {
        expect(m.condParts({ field: 'components', label: 'Компонент', op: 'in', values: ['A', 'B'] })).toEqual({
            label: 'Компонент',
            sym: '∈',
            values: 'A, B',
        });
        expect(m.condParts({ field: 'labels', label: 'Метки', op: 'empty', values: [] })).toEqual({ label: 'Метки', sym: 'пусто', values: '' });
        expect(m.condParts({ field: '@subtask_order', label: 'Порядок сабтаски', op: 'is', values: ['not_first'] })).toEqual({
            label: 'Порядок сабтаски',
            sym: '=',
            values: 'не первая',
        });
    });

    it('newRule and newCondition', () => {
        expect(m.newRule()).toEqual({ name: 'Новое правило', enabled: true, conditions: [], target: 'Testing' });
        expect(m.newCondition({ id: 'components', name: 'Компонент', kind: 'list' })).toEqual({
            field: 'components',
            label: 'Компонент',
            op: 'in',
            values: [],
        });
        expect(m.newCondition({ id: 'summary', name: 'Summary', kind: 'text' }).op).toBe('contains');
        expect(m.newCondition({ id: '@subtask_order', name: 'Порядок сабтаски', kind: 'computed' })).toMatchObject({
            op: 'is',
            values: ['not_first'],
        });
    });

    it('move returns a reordered copy', () => {
        const a = ['x', 'y', 'z'];
        expect(m.move(a, 0, 2)).toEqual(['y', 'z', 'x']);
        expect(m.move(a, 2, 0)).toEqual(['z', 'x', 'y']);
        expect(m.move(a, 1, 5)).toEqual(['x', 'z', 'y']);
        expect(a).toEqual(['x', 'y', 'z']);
    });

    it('clone and same', () => {
        const a = { rules: [{ name: 'a' }] };
        const b = m.clone(a);
        b.rules[0].name = 'b';
        expect(a.rules[0].name).toBe('a');
        expect(m.same(a, m.clone(a))).toBe(true);
        expect(m.same(a, b)).toBe(false);
    });

    it('targetText', () => {
        expect(m.targetText('Testing')).toBe('Testing');
        expect(m.targetText(null)).toBe('Не менять');
    });
});
