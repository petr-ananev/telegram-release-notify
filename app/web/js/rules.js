import { api } from './api.js';
import { closeRulePopover, openCondition, openFieldPicker, openList } from './rule-popover.js';
import { clone, condParts, move, newCondition, newRule, same, targetText } from './rules-model.js';
import { keepsTarget } from './state.js';
import { $, esc } from './util.js';

// Экран «02 Правила»: конструктор «если все условия → статус».
// draft — редактируемый набор, saved — сохранённый; превью считается на бэке по тикетам последнего поиска.

const PREVIEW_DELAY = 300;

let data = null; // ответ get_rules: ruleset, defaults, statuses, catalog, fields_fetched_at
let saved = null;
let draft = null;
let onSaved = () => {};
let previewTimer = null;
let dragFrom = null;
let bannerSource = null; // 'preview' — баннер с ошибками превью, его снимает следующее успешное превью

export const getDraft = () => draft;

// Раздел открыли: после нового поиска на «Запуске» превью должно считаться по нему.
export function onShow() {
    if (draft) schedulePreview(0);
}
export const isDirty = () => !!draft && !same(draft, saved);

export async function init(opts = {}) {
    onSaved = opts.onSaved || (() => {});
    data = await api.get_rules();
    saved = clone(data.ruleset);
    draft = clone(data.ruleset);
    bindStatic();
    render();
    schedulePreview(0);
}

// ── отрисовка ──
function fmtFetched(iso) {
    if (!iso) return 'поля JIRA загрузятся после первого поиска';
    const [date, time = ''] = iso.split('T');
    const [, m, d] = date.split('-');
    return `поля JIRA: ${d}.${m}, ${time.slice(0, 5)}`;
}

function condHtml(c, j) {
    const p = condParts(c);
    return `<button type="button" class="cond" data-c="${j}">${esc(p.label)} ${esc(p.sym)}${p.values ? ` <b>${esc(p.values)}</b>` : ''}</button>`;
}

function targetBtn(target, act) {
    return `<button type="button" class="rule-target${target === null ? ' keep' : ''}" data-act="${act}">${esc(targetText(target))}</button>`;
}

function cardHtml(rule, i) {
    const conds = rule.conditions.map(condHtml).join('<span class="kw">и</span>');
    return (
        `<div class="panel rule-card${rule.enabled ? '' : ' off'}" data-i="${i}" tabindex="0">` +
        `<div class="rule-hd"><span class="rule-drag" title="Перетащи, чтобы поменять порядок (или Alt+↑/↓)">⋮⋮</span>` +
        `<span class="rule-n">${i + 1}</span><input class="rule-name" value="${esc(rule.name)}" aria-label="Название правила" />` +
        `<span class="grow"></span>` +
        `<button type="button" class="rule-on${rule.enabled ? ' on' : ''}" data-act="toggle" title="${rule.enabled ? 'Выключить' : 'Включить'}">` +
        `<span class="xcb${rule.enabled ? ' on' : ''}"></span>Включено</button>` +
        `<button type="button" class="rule-x" data-act="delete" title="Удалить правило"></button></div>` +
        `<div class="rule-bd"><span class="kw">если</span>${conds}` +
        `<button type="button" class="add-dashed sm" data-act="add-cond">+ условие</button>` +
        `<span class="arrow">→</span>${targetBtn(rule.target, 'target')}</div>` +
        (rule.conditions.length ? '' : '<div class="hint warn rule-warn">без условий — сработает для всех тикетов</div>') +
        '</div>'
    );
}

const elseHtml = () =>
    '<div class="panel rule-card rule-else"><div class="rule-hd"><span class="rule-n">∗</span><span class="rule-else-nm">Остальные</span></div>' +
    `<div class="rule-bd"><span class="kw">иначе</span><span class="arrow">→</span>${targetBtn(draft.default, 'default-target')}</div></div>`;

function renderDirty() {
    document.querySelector('.nav-item[data-screen="rules"]')?.classList.toggle('dirty', isDirty());
}

function render() {
    $('rules-list').innerHTML = draft.rules.map(cardHtml).join('') + elseHtml();
    $('rules-fields-info').textContent = `Сверху вниз, срабатывает первое подходящее · ${fmtFetched(data.fields_fetched_at)}`;
    $('rules-qa').innerHTML =
        draft.qa_statuses
            .map((s) => `<span class="chip-user rule-qa" data-s="${esc(s)}">${esc(s)}<button type="button" class="chip-x">✕</button></span>`)
            .join('') + '<button type="button" class="add-dashed sm" id="btn-qa-add">+ статус</button>';
    bindCards();
    bindQa();
    renderDirty();
}

function showBanner(text, source = 'action') {
    const b = $('rules-banner');
    if (!b) return;
    bannerSource = text ? source : null;
    b.classList.toggle('hidden', !text);
    b.textContent = text || '';
}

// ── превью ──
const previewTarget = (row) => (keepsTarget(row.skip_reason) ? row.target : null);

function pillClass(row) {
    if (previewTarget(row) === null) return 'skip';
    if (row.target === 'Closed') return 'cl';
    return row.type === 'Bug' ? 'bug' : '';
}

function renderPreview(rows) {
    const box = $('rules-preview');
    if (!box) return;
    if (!rows || !rows.length) {
        box.innerHTML = '<h3>Как сработает</h3><p class="hint">Найди тикеты на экране «Запуск», чтобы увидеть, как сработают правила.</p>';
        return;
    }
    box.innerHTML =
        `<h3>Как сработает <span class="hint">последний поиск · ${rows.length}</span></h3>` +
        rows
            .map((r) => {
                const meta = [r.components.join(', '), r.order].filter(Boolean).join(' · ');
                const rule = r.rule === 'по умолчанию' ? 'иначе' : r.rule;
                const target = previewTarget(r) ?? 'не менять';
                return (
                    `<div class="pv-row" data-key="${esc(r.key)}"><span class="k">${esc(r.key)}</span><span>${esc(r.type)}</span>` +
                    `<span class="pv-meta">${esc(meta)}</span><span class="pv-rule">${esc(rule)}</span>` +
                    `<span><span class="pill-b ${pillClass(r)}">${esc(target)}</span></span></div>`
                );
            })
            .join('');
}

async function runPreview() {
    let res;
    try {
        res = await api.preview_rules(draft);
    } catch {
        return;
    }
    if (!res || res.error === 'busy') return;
    if (res.errors) {
        showBanner(res.errors.join('; '), 'preview');
        return;
    }
    if (bannerSource === 'preview') showBanner(null);
    renderPreview(res.rows || []);
}

function schedulePreview(delay = PREVIEW_DELAY) {
    clearTimeout(previewTimer);
    previewTimer = setTimeout(runPreview, delay);
}

function changed({ rerender = true } = {}) {
    if (rerender) render();
    else renderDirty();
    schedulePreview();
}

// ── карточки ──
function fieldFor(cond) {
    return data.catalog.find((f) => f.id === cond.field) || { id: cond.field, name: cond.label || cond.field, kind: 'list', values: null, group: 'project' };
}

const chipEl = (i, j) => $('rules-list').querySelector(`.rule-card[data-i="${i}"] .cond[data-c="${j}"]`);

function editCondition(i, j, anchor) {
    const cond = draft.rules[i].conditions[j];
    openCondition(anchor, {
        cond,
        field: fieldFor(cond),
        onApply: (c) => {
            draft.rules[i].conditions[j] = c;
            changed();
        },
        onDelete: () => {
            draft.rules[i].conditions.splice(j, 1);
            changed();
        },
        onChangeField: () => pickField(anchor, (f) => replaceCondition(i, j, f)),
    });
}

function replaceCondition(i, j, field) {
    draft.rules[i].conditions[j] = newCondition(field);
    changed();
    const chip = chipEl(i, j);
    if (chip) editCondition(i, j, chip);
}

function pickField(anchor, onPick) {
    openFieldPicker(anchor, { catalog: data.catalog, onPick });
}

function addCondition(i, anchor) {
    pickField(anchor, (f) => {
        draft.rules[i].conditions.push(newCondition(f));
        replaceCondition(i, draft.rules[i].conditions.length - 1, f);
    });
}

function pickStatus(anchor, current, onPick) {
    openList(anchor, {
        title: 'Перевести в',
        options: [...data.statuses.map((s) => ({ value: s, label: s, sel: s === current })), { value: null, label: 'Не менять', sel: current === null }],
        onPick,
    });
}

function reorder(from, to) {
    if (to < 0 || to >= draft.rules.length || from === to) return;
    draft.rules = move(draft.rules, from, to);
    changed();
    $('rules-list').querySelector(`.rule-card[data-i="${to}"]`)?.focus();
}

function bindCards() {
    const list = $('rules-list');
    list.querySelectorAll('.rule-card[data-i]').forEach((card) => {
        const i = Number(card.dataset.i);
        const rule = draft.rules[i];
        card.querySelector('.rule-name').oninput = (e) => {
            rule.name = e.target.value;
            changed({ rerender: false });
        };
        card.querySelector('[data-act="toggle"]').onclick = () => {
            rule.enabled = !rule.enabled;
            changed();
        };
        card.querySelector('[data-act="delete"]').onclick = () => {
            draft.rules.splice(i, 1);
            changed();
        };
        card.querySelector('[data-act="add-cond"]').onclick = (e) => addCondition(i, e.currentTarget);
        card.querySelector('[data-act="target"]').onclick = (e) =>
            pickStatus(e.currentTarget, rule.target, (v) => {
                rule.target = v;
                changed();
            });
        card.querySelectorAll('.cond').forEach((chip) => (chip.onclick = () => editCondition(i, Number(chip.dataset.c), chip)));
        card.onkeydown = (e) => {
            if (!e.altKey || e.target.closest('input')) return;
            if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
                e.preventDefault();
                reorder(i, i + (e.key === 'ArrowUp' ? -1 : 1));
            }
        };
        // перетаскивание: только за ручку
        card.querySelector('.rule-drag').onpointerdown = () => (card.draggable = true);
        card.ondragstart = (e) => {
            dragFrom = i;
            e.dataTransfer?.setData('text/plain', String(i));
            card.classList.add('dragging');
        };
        card.ondragend = () => {
            card.draggable = false;
            card.classList.remove('dragging');
        };
        card.ondragover = (e) => {
            if (dragFrom !== null) e.preventDefault();
        };
        card.ondrop = (e) => {
            e.preventDefault();
            const from = dragFrom;
            dragFrom = null;
            if (from !== null) reorder(from, i);
        };
    });
    list.querySelector('[data-act="default-target"]').onclick = (e) =>
        pickStatus(e.currentTarget, draft.default, (v) => {
            draft.default = v;
            changed();
        });
}

function bindQa() {
    $('rules-qa')
        .querySelectorAll('.rule-qa .chip-x')
        .forEach((x) => {
            x.onclick = () => {
                const s = x.parentElement.dataset.s;
                draft.qa_statuses = draft.qa_statuses.filter((q) => q !== s);
                changed();
            };
        });
    $('btn-qa-add').onclick = (e) =>
        openList(e.currentTarget, {
            title: 'Статус для переназначения',
            options: data.statuses.filter((s) => !draft.qa_statuses.includes(s)).map((s) => ({ value: s, label: s })),
            onPick: (s) => {
                draft.qa_statuses = [...draft.qa_statuses, s];
                changed();
            },
        });
}

// ── действия экрана ──
export async function save() {
    closeRulePopover();
    let res;
    try {
        res = await api.save_rules(draft);
    } catch (e) {
        showBanner('Не удалось сохранить: ' + e);
        return;
    }
    if (res.error === 'busy') return showBanner('Дождись окончания выполнения и сохрани снова.');
    if (!res.ok) return showBanner((res.errors || []).join('; '));
    saved = clone(draft);
    showBanner(null);
    render();
    onSaved(res.tickets || []);
}

function cancel() {
    draft = clone(saved);
    showBanner(null);
    changed();
}

function reset() {
    draft = clone(data.defaults);
    changed();
}

async function refreshFields() {
    const res = await api.refresh_jira_fields();
    if (res.error === 'no_search') return showBanner('Сначала найди тикеты на экране «Запуск»: поля берутся из их проекта.');
    if (res.error === 'busy') return showBanner('Дождись окончания выполнения.');
    if (res.error) return showBanner(`Не удалось загрузить поля JIRA: ${res.detail || res.error}`);
    data.catalog = res.catalog;
    data.fields_fetched_at = res.fields_fetched_at;
    showBanner(null);
    render();
}

async function importRules() {
    const res = await api.import_rules();
    if (res.ruleset) {
        draft = res.ruleset;
        showBanner(null);
        changed();
    } else if (res.error) {
        showBanner(`Импорт не удался: ${res.error}`);
    }
}

function bindStatic() {
    $('btn-rule-add').onclick = () => {
        draft.rules.push(newRule());
        changed();
        const i = draft.rules.length - 1;
        const btn = $('rules-list').querySelector(`.rule-card[data-i="${i}"] [data-act="add-cond"]`);
        if (btn) addCondition(i, btn);
    };
    $('btn-fields-refresh').onclick = refreshFields;
    $('btn-rules-import').onclick = importRules;
    $('btn-rules-export').onclick = () => api.export_rules(draft).catch(() => {});
    document.querySelector('[data-action="rules-save"]').onclick = save;
    document.querySelector('[data-action="rules-cancel"]').onclick = cancel;
    document.querySelector('[data-action="rules-reset"]').onclick = reset;
}
