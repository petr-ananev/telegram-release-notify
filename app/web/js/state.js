export const state = {};

export function reset() {
    Object.assign(state, {
        phase: 'input', // input | review | stale | running | done
        mode: 'manual',
        env: '',
        release: '',
        rc: '',
        title: '',
        fromTag: null,
        toTag: null,
        commitCount: 0,
        qaStatuses: [],
        browseUrl: '', // https://<jira>/browse/ — для ссылок на тикеты
        tickets: [],
        errors: {},
        selection: new Set(),
        anchor: null,
        telegram: null, // null | { sending } | { ok, error, message }
        finishedAt: null,
    });
}
reset();

// «already» — тикет уже в цели: статус не трогаем, но цель остаётся (от неё зависит назначение на QA).
export const keepsTarget = (skipReason) => !skipReason || skipReason === 'already';

export const defaultTarget = (t) => (keepsTarget(t.skipReason) ? t.target : null);

export const effectiveTarget = (t) => (t.override === undefined ? defaultTarget(t) : t.override);

export const isManual = (t) => t.override !== undefined;

// Значение, совпадающее с дефолтом, ручным выбором не считается.
export function setOverride(t, value) {
    t.override = value === undefined || value === defaultTarget(t) ? undefined : value;
}

export function manualOverrides() {
    const out = {};
    for (const t of state.tickets) if (t.selected && isManual(t)) out[t.key] = t.override;
    return out;
}
