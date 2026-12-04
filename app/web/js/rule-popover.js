import { ORDER_VALUES, SUBTASK_ORDER, needsValues, opsFor } from './rules-model.js';
import { esc } from './util.js';

// Поповеры конструктора правил: список (статусы), выбор поля, редактор условия.
// Один элемент #rule-popover в body; закрывается по Esc, клику снаружи и прокрутке.

const GROUPS = [
    ['frequent', 'частые'],
    ['computed', 'вычисляемые'],
    ['project', 'все поля проекта'],
];

let listeners = null;

function popEl() {
    let pop = document.getElementById('rule-popover');
    if (!pop) {
        pop = document.createElement('div');
        pop.id = 'rule-popover';
        pop.className = 'rule-pop hidden';
        document.body.appendChild(pop);
    }
    return pop;
}

export function closeRulePopover() {
    const pop = document.getElementById('rule-popover');
    if (pop) pop.classList.add('hidden');
    if (listeners) {
        document.removeEventListener('keydown', listeners.key);
        document.removeEventListener('mousedown', listeners.down);
        document.removeEventListener('scroll', listeners.scroll, true);
        listeners = null;
    }
}

export const isRulePopoverOpen = () => {
    const pop = document.getElementById('rule-popover');
    return !!pop && !pop.classList.contains('hidden');
};

function show(anchor, html, bind) {
    closeRulePopover();
    const pop = popEl();
    pop.innerHTML = html;
    bind(pop);
    const rect = anchor.getBoundingClientRect();
    pop.classList.remove('hidden');
    pop.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - pop.offsetWidth - 8))}px`;
    // снизу, если влезает; иначе сверху; иначе прижать к низу окна, не выше 8px
    const h = pop.offsetHeight;
    const below = rect.bottom + 6;
    let top = below;
    if (below + h > window.innerHeight - 8) {
        top = rect.top - 6 - h >= 8 ? rect.top - 6 - h : Math.max(8, window.innerHeight - 8 - h);
    }
    pop.style.top = `${top}px`;
    listeners = {
        key: (e) => {
            if (e.key === 'Escape') closeRulePopover();
        },
        down: (e) => {
            if (!pop.contains(e.target) && !anchor.contains(e.target)) closeRulePopover();
        },
        scroll: (e) => {
            if (!pop.contains(e.target)) closeRulePopover();
        },
    };
    document.addEventListener('keydown', listeners.key);
    document.addEventListener('mousedown', listeners.down);
    document.addEventListener('scroll', listeners.scroll, true);
    return pop;
}

// ── простой список (статусы, QA-статусы) ──
export function openList(anchor, { title, options, onPick }) {
    const html =
        (title ? `<div class="rp-title">${esc(title)}</div>` : '') +
        '<div class="rp-list">' +
        options
            .map(
                (o, i) =>
                    `<button type="button" class="rp-opt${o.sel ? ' sel' : ''}" data-i="${i}">` +
                    `<span class="rp-ck">${o.sel ? '✓' : ''}</span>${esc(o.label)}</button>`,
            )
            .join('') +
        '</div>';
    show(anchor, html, (pop) => {
        pop.querySelectorAll('.rp-opt').forEach((b) => {
            b.onclick = (e) => {
                e.stopPropagation();
                closeRulePopover();
                onPick(options[Number(b.dataset.i)].value);
            };
        });
    });
}

// ── выбор поля ──
function fieldListHtml(catalog, query) {
    const q = query.trim().toLowerCase();
    const items = catalog.filter((f) => !q || f.name.toLowerCase().includes(q) || f.id.toLowerCase().includes(q));
    return GROUPS.map(([group, caption]) => {
        const inGroup = items.filter((f) => f.group === group);
        if (!inGroup.length) return '';
        return (
            `<div class="rp-grp">${caption}</div>` +
            inGroup
                .map((f) => {
                    const dis = f.kind === 'unsupported';
                    const tag = dis ? 'позже' : f.kind === 'text' ? 'текст' : f.kind === 'computed' ? 'вычисляемое' : f.values ? 'список' : 'ввод';
                    return (
                        `<button type="button" class="rp-opt${dis ? ' dis' : ''}" data-id="${esc(f.id)}"${dis ? ' disabled' : ''}>` +
                        `${esc(f.name)}<span class="rp-tag">${tag}</span></button>`
                    );
                })
                .join('')
        );
    }).join('');
}

export function openFieldPicker(anchor, { catalog, onPick }) {
    const html = '<input class="rp-search" placeholder="Поле JIRA…" autocomplete="off" /><div class="rp-list rp-fields"></div>';
    show(anchor, html, (pop) => {
        const list = pop.querySelector('.rp-fields');
        const render = (query) => {
            list.innerHTML = fieldListHtml(catalog, query);
            list.querySelectorAll('.rp-opt:not(.dis)').forEach((b) => {
                b.onclick = (e) => {
                    e.stopPropagation();
                    const field = catalog.find((f) => f.id === b.dataset.id);
                    closeRulePopover();
                    onPick(field);
                };
            });
        };
        pop.querySelector('.rp-search').oninput = (e) => render(e.target.value);
        render('');
    });
    popEl().querySelector('.rp-search')?.focus();
}

// ── редактор условия ──
export function openCondition(anchor, { cond, field, onApply, onDelete, onChangeField }) {
    const draft = { ...cond, values: [...(cond.values || [])] };
    const ops = opsFor(field.kind);
    if (!ops.some((o) => o.op === draft.op) && ops.length) draft.op = ops[0].op;

    const html =
        `<div class="rp-row"><span class="rp-l">поле</span>` +
        `<button type="button" class="rp-field" data-act="field">${esc(field.name)}<span class="rp-caret">▾</span></button></div>` +
        `<div class="rp-row"><span class="rp-l">если</span><div class="seg rp-ops">` +
        ops.map((o) => `<button type="button" data-op="${o.op}">${esc(o.label)}</button>`).join('') +
        `</div></div><div class="rp-values"></div>` +
        `<div class="rp-ft"><button type="button" class="link warn" data-act="delete">Удалить условие</button>` +
        `<span class="grow"></span><button type="button" class="rp-done" data-act="done">Готово</button></div>`;

    show(anchor, html, (pop) => {
        const box = pop.querySelector('.rp-values');

        const renderOps = () =>
            pop.querySelectorAll('.rp-ops [data-op]').forEach((b) => b.classList.toggle('on', b.dataset.op === draft.op));

        const renderValues = () => {
            box.innerHTML = '';
            if (!needsValues(draft.op)) return;
            if (field.id === SUBTASK_ORDER) {
                box.innerHTML = Object.entries(ORDER_VALUES)
                    .map(([v, label]) => `<button type="button" class="rp-opt${draft.values[0] === v ? ' on' : ''}" data-v="${v}"><span class="rp-cb"></span>${label}</button>`)
                    .join('');
                box.querySelectorAll('.rp-opt').forEach((b) => {
                    b.onclick = () => {
                        draft.values = [b.dataset.v];
                        renderValues();
                    };
                });
                return;
            }
            if (draft.op === 'contains') {
                box.innerHTML = `<input class="rp-text" placeholder="Подстрока…" value="${esc(draft.values[0] || '')}" />`;
                box.querySelector('.rp-text').oninput = (e) => (draft.values = [e.target.value]);
                return;
            }
            if (Array.isArray(field.values)) {
                box.innerHTML = `<input class="rp-search" placeholder="Найти…" autocomplete="off" /><div class="rp-list"></div>` + `<div class="rp-count">${field.values.length} значений</div>`;
                const list = box.querySelector('.rp-list');
                const renderList = (query) => {
                    const q = query.trim().toLowerCase();
                    // отмеченные — первыми, чтобы не искать их среди сотни компонентов
                    const rest = field.values.filter((v) => !draft.values.includes(v));
                    const all = [...draft.values, ...rest].filter((v) => !q || v.toLowerCase().includes(q));
                    list.innerHTML = all
                        .map((v) => `<button type="button" class="rp-opt${draft.values.includes(v) ? ' on' : ''}" data-v="${esc(v)}"><span class="rp-cb"></span>${esc(v)}</button>`)
                        .join('');
                    list.querySelectorAll('.rp-opt').forEach((b) => {
                        b.onclick = () => {
                            const v = b.dataset.v;
                            draft.values = draft.values.includes(v) ? draft.values.filter((x) => x !== v) : [...draft.values, v];
                            b.classList.toggle('on', draft.values.includes(v));
                        };
                    });
                };
                box.querySelector('.rp-search').oninput = (e) => renderList(e.target.value);
                renderList('');
                return;
            }
            // свободный ввод: чипы
            box.innerHTML =
                '<div class="rp-chips">' +
                draft.values.map((v) => `<span class="rp-chip" data-v="${esc(v)}">${esc(v)}<button type="button" class="rp-x">✕</button></span>`).join('') +
                '</div><input class="rp-chip-input" placeholder="значение, Enter или запятая" />';
            box.querySelectorAll('.rp-chip .rp-x').forEach((x) => {
                x.onclick = () => {
                    const v = x.parentElement.dataset.v;
                    draft.values = draft.values.filter((d) => d !== v);
                    renderValues();
                };
            });
            const input = box.querySelector('.rp-chip-input');
            const add = () => {
                const parts = input.value
                    .split(',')
                    .map((p) => p.trim())
                    .filter(Boolean);
                draft.values = [...draft.values, ...parts.filter((p) => !draft.values.includes(p))];
                renderValues();
                box.querySelector('.rp-chip-input')?.focus();
            };
            input.onkeydown = (e) => {
                if (e.key === 'Enter' || e.key === ',') {
                    e.preventDefault();
                    add();
                }
            };
        };

        pop.querySelectorAll('.rp-ops [data-op]').forEach((b) => {
            b.onclick = () => {
                if (draft.op === b.dataset.op) return;
                draft.op = b.dataset.op;
                if (!needsValues(draft.op)) draft.values = [];
                renderOps();
                renderValues();
            };
        });
        pop.querySelector('[data-act="field"]').onclick = () => {
            closeRulePopover();
            onChangeField();
        };
        pop.querySelector('[data-act="delete"]').onclick = () => {
            closeRulePopover();
            onDelete();
        };
        pop.querySelector('[data-act="done"]').onclick = () => {
            const pending = pop.querySelector('.rp-chip-input');
            if (pending && pending.value.trim()) {
                pending.value
                    .split(',')
                    .map((p) => p.trim())
                    .filter(Boolean)
                    .forEach((p) => draft.values.includes(p) || draft.values.push(p));
            }
            const values = draft.op === 'contains' ? draft.values.map((v) => v.trim()).filter(Boolean) : needsValues(draft.op) ? draft.values : [];
            closeRulePopover();
            onApply({ field: draft.field, label: draft.label, op: draft.op, values });
        };
        renderOps();
        renderValues();
    });
}
