// Чистые функции конструктора правил: без DOM и без api.

export const SUBTASK_ORDER = '@subtask_order';
export const ORDER_VALUES = { first: 'первая', not_first: 'не первая' };

const OPS = {
    in: { op: 'in', label: 'входит в', sym: '∈' },
    not_in: { op: 'not_in', label: 'не входит', sym: '∉' },
    empty: { op: 'empty', label: 'пусто', sym: 'пусто' },
    not_empty: { op: 'not_empty', label: 'не пусто', sym: 'не пусто' },
    contains: { op: 'contains', label: 'содержит', sym: 'содержит' },
    is: { op: 'is', label: '=', sym: '=' },
};

const OPS_BY_KIND = {
    list: ['in', 'not_in', 'empty', 'not_empty'],
    text: ['contains', 'empty', 'not_empty'],
    computed: ['is'],
};

export const opsFor = (kind) => (OPS_BY_KIND[kind] || []).map((op) => OPS[op]);

export const needsValues = (op) => op === 'in' || op === 'not_in' || op === 'contains' || op === 'is';

export function condParts(cond) {
    const sym = OPS[cond.op]?.sym ?? cond.op;
    if (!needsValues(cond.op)) return { label: cond.label || cond.field, sym, values: '' };
    const values = (cond.values || []).map((v) => (cond.field === SUBTASK_ORDER ? ORDER_VALUES[v] || v : v));
    return { label: cond.label || cond.field, sym, values: values.join(', ') };
}

export const newRule = () => ({ name: 'Новое правило', enabled: true, conditions: [], target: 'Testing' });

export function newCondition(field) {
    const op = field.kind === 'computed' ? 'is' : field.kind === 'text' ? 'contains' : 'in';
    return { field: field.id, label: field.name, op, values: field.id === SUBTASK_ORDER ? ['not_first'] : [] };
}

export function move(arr, from, to) {
    const out = [...arr];
    const [item] = out.splice(from, 1);
    out.splice(Math.max(0, Math.min(to, out.length)), 0, item);
    return out;
}

export const clone = (x) => JSON.parse(JSON.stringify(x));

export const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

export const targetText = (t) => t ?? 'Не менять';
