import { describe, expect, it } from 'vitest';
import * as columns from '../js/columns.js';

const EQ = { key: 0.25, task: 0.25, flow: 0.25, why: 0.25 };
const sum = (w) => Object.values(w).reduce((a, b) => a + b, 0);

describe('columns model', () => {
    it('defaults sum to 1 and build the grid template', () => {
        columns.setWidths({});
        const w = columns.widths();
        expect(sum(w)).toBeCloseTo(1);
        expect(columns.template()).toBe(
            `18px minmax(0, ${w.key}fr) minmax(0, ${w.task}fr) minmax(0, ${w.flow}fr) 128px minmax(0, ${w.why}fr)`,
        );
    });

    it('uses saved widths when complete, defaults otherwise', () => {
        columns.setWidths(EQ);
        expect(columns.widths()).toEqual(EQ);
        columns.setWidths({ key: 0.5 });
        expect(columns.widths()).toEqual(columns.DEFAULTS);
    });

    it('resizePair moves width between the two neighbours only', () => {
        const r = columns.resizePair(EQ, 'key', 'task', 100, 1000);
        expect(r.key).toBeCloseTo(0.35);
        expect(r.task).toBeCloseTo(0.15);
        expect(r.flow).toBe(0.25);
        expect(r.why).toBe(0.25);
        expect(sum(r)).toBeCloseTo(1);
    });

    it('resizePair stops at the minimum width of either neighbour', () => {
        const grow = columns.resizePair(EQ, 'key', 'task', 500, 1000);
        expect(grow.task * 1000).toBeCloseTo(columns.MIN_PX.task);
        const shrink = columns.resizePair(EQ, 'key', 'task', -500, 1000);
        expect(shrink.key * 1000).toBeCloseTo(columns.MIN_PX.key);
    });

    it('the header names every column, the assignee one included', () => {
        document.body.innerHTML = columns.headerHtml();
        expect([...document.querySelectorAll('.row.head > span')].map((c) => c.textContent)).toEqual([
            '',
            'Ключ',
            'Задача',
            'Статус → цель',
            'Исполнитель',
            'Правило',
        ]);
    });

    it('resizePair is a no-op without layout width', () => {
        expect(columns.resizePair(EQ, 'key', 'task', 50, 0)).toEqual(EQ);
    });
});
