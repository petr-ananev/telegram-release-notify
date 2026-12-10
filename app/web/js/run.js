import { api } from './api.js';
import * as columns from './columns.js';
import { showModal } from './modal.js';
import * as panes from './panes.js';
import { effectiveTarget, isManual, manualOverrides, reset as resetState, setOverride, state } from './state.js';
import { closePicker, commonStatuses, isPickerOpen, openPicker } from './status-picker.js';
import { $, esc, parseTag, plural, sortTagsDesc, timeNow } from './util.js';
import { setAddress } from './window.js';

const INPUT_IDS = ['gitlab-tag', 'gitlab-env', 'env', 'release', 'rc', 'commits'];
const SKIP_TEXT = {
    already: (t) => `уже в ${t.status}`,
    no_path: (t) => `нет пути в ${t.target}`,
    unknown_type: () => 'тип не в матрице',
    unknown_status: () => 'статус не в матрице',
    rule_keep: (t) => (t.rule === 'по умолчанию' ? 'по умолчанию: не менять' : `правило «${t.rule}»: не менять`),
};
const MESSAGES = {
    no_tag: 'Укажи тег релиза.',
    no_tickets: 'Тикеты не найдены (ожидается формат DEV-12345).',
    busy: 'Дождись окончания текущей операции.',
};

let navigate = () => {};
let fetching = false;

const inputsLocked = () => fetching || state.phase === 'running' || state.phase === 'done';
const rowsLocked = () => inputsLocked() || state.phase === 'stale';
const findTicket = (key) => state.tickets.find((t) => t.key === key);

// ── баннер ──────────────────────────────────────────────────────────────────
export function showBanner(html) {
    const b = $('run-banner');
    b.classList.toggle('hidden', !html);
    b.innerHTML = html || '';
}

function connectionsBanner(html) {
    showBanner(`${html} <button class="link" id="banner-open-conn">Открыть подключения</button>`);
    $('banner-open-conn').onclick = () => navigate('connections');
}

export function showFetchError(res) {
    if (res.error === 'config') return connectionsBanner('Настройки неполные — заполни подключения.');
    if (res.error === 'gitlab_config') return connectionsBanner('GitLab не настроен — заполни хост, токен и проект.');
    if (res.error === 'jira_connect') return connectionsBanner(`JIRA недоступна — проверь логин и пароль. <small>${esc(res.detail)}</small>`);
    if (res.error === 'no_previous_tag') return showBanner(esc(res.detail || 'Нет предыдущего тега.'));
    if (res.error === 'gitlab_fetch') return showBanner(`Ошибка GitLab: <small>${esc(res.detail)}</small>`);
    showBanner(esc(MESSAGES[res.error] || `Ошибка: ${res.detail || res.error}`));
}

// ── режим ввода ─────────────────────────────────────────────────────────────
export async function loadGitlabTags() {
    const hint = $('gitlab-hint');
    hint.textContent = 'Загружаю теги…';
    try {
        const res = await api.get_gitlab_tags();
        if (res.error === 'gitlab_config') {
            hint.textContent = 'GitLab не настроен.';
            connectionsBanner('GitLab не настроен — заполни хост, токен и проект.');
            return;
        }
        if (res.error) {
            hint.textContent = `Ошибка загрузки тегов: ${res.detail || res.error}`;
            return;
        }
        const tags = sortTagsDesc(res.tags || []);
        $('gitlab-tags').innerHTML = tags.map((t) => `<option value="${esc(t)}"></option>`).join('');
        hint.textContent = `${tags.length} тегов — релиз и RC берутся из тега, коммиты — между ним и предыдущим`;
    } catch (e) {
        hint.textContent = `Ошибка загрузки тегов: ${String(e)}`;
    }
}

export function setMode(mode, { persist = true } = {}) {
    state.mode = mode;
    const gitlab = mode === 'gitlab';
    document.querySelectorAll('#mode-seg [data-mode]').forEach((b) => b.classList.toggle('on', b.dataset.mode === mode));
    $('fields-gitlab').classList.toggle('hidden', !gitlab);
    $('gitlab-hint').classList.toggle('hidden', !gitlab);
    $('fields-manual').classList.toggle('hidden', gitlab);
    $('commits-wrap').classList.toggle('hidden', gitlab);
    if (gitlab && !$('gitlab-tags').children.length) loadGitlabTags();
    if (persist) api.set_ui_prefs({ last_input_mode: mode }).catch((e) => console.error(e));
}

function onModeClick(mode) {
    if (mode === state.mode || inputsLocked()) return;
    setMode(mode);
    markStale();
}

export function markStale() {
    if (state.phase !== 'review') return;
    state.phase = 'stale';
    closePicker();
    state.selection = new Set();
    state.anchor = null;
    render();
}

// ── поиск ───────────────────────────────────────────────────────────────────
export function readInputs() {
    if (state.mode === 'gitlab') {
        const env = $('gitlab-env').value.trim();
        const tag = $('gitlab-tag').value.trim();
        if (!env || !tag) return { error: 'Заполни окружение и выбери тег.' };
        return { env, tag, ...parseTag(tag), title: tag };
    }
    const env = $('env').value.trim();
    const release = $('release').value.trim();
    const rc = $('rc').value.trim();
    const text = $('commits').value.trim();
    if (!env || !release || !rc || !text) return { error: 'Заполни окружение, релиз, RC и коммиты.' };
    return { env, release, rc, text, title: `${release}-rc${rc}` };
}

const toTicket = (t) => ({
    key: t.key,
    summary: t.summary,
    type: t.type,
    components: t.components || [],
    status: t.status,
    target: t.target,
    rule: t.rule,
    skipReason: t.skip_reason || null,
    statuses: t.statuses || [],
    assignee: t.assignee || '',
    selected: true,
    override: undefined,
    progress: undefined,
    result: undefined,
});

export async function onFind() {
    const input = readInputs();
    if (input.error) {
        showBanner(esc(input.error));
        return;
    }
    showBanner(null);
    const btn = $('btn-main');
    fetching = true;
    renderControls();
    btn.disabled = true;
    btn.textContent = 'Загружаю тикеты…';
    let res;
    try {
        res = state.mode === 'gitlab' ? await api.fetch_from_gitlab(input.tag) : await api.parse_and_fetch(input.text);
    } catch (e) {
        res = { error: 'exception', detail: String(e) };
    } finally {
        fetching = false;
    }
    if (res.error) {
        showFetchError(res);
        renderControls();
        return;
    }
    Object.assign(state, {
        phase: 'review',
        env: input.env,
        release: input.release,
        rc: input.rc,
        title: input.title,
        fromTag: res.from_tag || null,
        toTag: res.to_tag || null,
        commitCount: res.commit_count || 0,
        qaStatuses: res.qa_statuses || [],
        browseUrl: res.browse_url || '',
        tickets: (res.tickets || []).map(toTicket),
        errors: res.errors || {},
        selection: new Set(),
        anchor: null,
        telegram: null,
        finishedAt: null,
    });
    render();
}

// ── отрисовка ───────────────────────────────────────────────────────────────
export function renderHeader() {
    const done = state.phase === 'done';
    $('run-kicker').textContent = done ? 'Запуск / результат' : 'Запуск / уведомление QA';
    $('run-title').textContent = state.title || 'Новый релиз';
    let meta = '';
    if (done) {
        const ran = state.tickets.filter((t) => t.result);
        const ok = ran.filter((t) => t.result.ok).length;
        const tail = ran.length ? `<b>${ok}</b> из <b>${ran.length}</b> без ошибок` : 'выполнение прервано';
        meta = `${esc(state.env)} · выполнено в ${esc(state.finishedAt)}<br>${tail}`;
    } else if (state.tickets.length || Object.keys(state.errors).length) {
        const n = state.tickets.length + Object.keys(state.errors).length;
        const after = state.fromTag ? `после <b>${esc(state.fromTag)}</b><br>` : '';
        const commits = plural(state.commitCount, ['коммит', 'коммита', 'коммитов']);
        meta = `${after}<b>${state.commitCount}</b> ${commits} · <b>${n}</b> ${plural(n, ['тикет', 'тикета', 'тикетов'])}`;
    }
    $('run-meta').innerHTML = meta;
}

export function renderControls() {
    const p = state.phase;
    const btn = $('btn-main');
    INPUT_IDS.forEach((id) => ($(id).disabled = inputsLocked()));
    document.querySelectorAll('#mode-seg [data-mode]').forEach((b) => (b.disabled = inputsLocked()));
    const n = state.tickets.filter((t) => t.selected).length;
    if (p === 'review') {
        btn.textContent = `Выполнить (${n})`;
        btn.disabled = n === 0;
        btn.dataset.action = 'execute';
    } else if (p === 'running') {
        btn.textContent = 'Выполняется…';
        btn.disabled = true;
        btn.dataset.action = '';
    } else if (p === 'done') {
        btn.textContent = 'Новый прогон';
        btn.disabled = false;
        btn.dataset.action = 'new-run';
    } else {
        btn.textContent = 'Найти тикеты';
        btn.disabled = false;
        btn.dataset.action = 'find';
    }
    $('btn-preview').classList.toggle('hidden', p !== 'review');
    $('btn-back').classList.toggle('hidden', p !== 'done');
}

const assigns = (t) => {
    const eff = effectiveTarget(t);
    return eff !== null && state.qaStatuses.includes(eff);
};

// Исполнитель после прогона: логин QA, «не меняется» или «некому назначить».
export function whoHtml(t) {
    if (!assigns(t)) return '<span class="who none">не меняется</span>';
    if (!t.assignee) return '<span class="who warn">некому назначить</span>';
    return `<span class="who" title="${esc(t.assignee)}">${esc(t.assignee)}</span>`;
}

export function whyHtml(t) {
    const r = t.result;
    if (r) {
        if (!r.ok) {
            const retry = state.phase === 'done' ? ' <button class="link warn" data-act="retry">повторить</button>' : '';
            return `<span class="warn">${esc(r.detail)}</span>${retry}`;
        }
        if (r.skipped) return 'статус не менялся';
        if (r.assignee) return `назначен ${esc(r.assignee)}`;
        return `${r.steps} ${plural(r.steps, ['переход', 'перехода', 'переходов'])}`;
    }
    if (isManual(t)) return '<span class="man">вручную</span> <button class="link" data-act="reset">сбросить</button>';
    if (t.skipReason) return esc(SKIP_TEXT[t.skipReason]?.(t) ?? t.skipReason);
    return t.rule === 'по умолчанию' ? 'по умолчанию' : `правило: ${esc(t.rule)}`;
}

// Ключ тикета — ссылка на JIRA; target=_blank → pywebview откроет системный браузер.
const keyHtml = (key) =>
    state.browseUrl
        ? `<a class="k" href="${esc(state.browseUrl + key)}" target="_blank" rel="noopener noreferrer">${esc(key)}</a>`
        : `<span class="k">${esc(key)}</span>`;

function rowHtml(t) {
    const locked = rowsLocked();
    const eff = effectiveTarget(t);
    let lead;
    if (t.progress === 'running') lead = '<span class="spinner"></span>';
    else if (t.result) lead = t.result.ok ? '<span class="res ok">✓</span>' : '<span class="res warn">⚠</span>';
    else lead = `<input type="checkbox" class="cb" ${t.selected ? 'checked' : ''} ${locked ? 'disabled' : ''}>`;
    const cls = eff === null ? 'skip' : eff === 'Closed' ? 'cl' : t.type === 'Bug' ? 'bug' : '';
    const kind = [t.type, ...t.components].filter(Boolean).join(' · ');
    return (
        `<div class="row${state.selection.has(t.key) ? ' bsel' : ''}${t.selected ? '' : ' off'}" data-key="${esc(t.key)}">` +
        `${lead}${keyHtml(t.key)}` +
        `<span class="sum"><span class="s" title="${esc(t.summary)}">${esc(t.summary)}</span><span class="t">${esc(kind)}</span></span>` +
        `<span class="flow"><span class="pill-a">${esc(t.status)}</span>→` +
        `<button class="pill-b ${cls}${isManual(t) ? ' ovr' : ''}" data-act="pick" ${locked ? 'disabled' : ''}>` +
        `${esc(eff === null ? 'не менять' : eff)}</button></span>` +
        `${whoHtml(t)}<span class="why">${whyHtml(t)}</span></div>`
    );
}

function errorRowHtml(key, err) {
    return (
        `<div class="row err-row" data-key="${esc(key)}"><span class="res warn">⚠</span>` +
        `${keyHtml(key)}<span class="sum">не загружен</span><span class="why warn">${esc(err)}</span></div>`
    );
}

export function renderList() {
    const box = $('ticket-list');
    const empty = !state.tickets.length && !Object.keys(state.errors).length;
    box.classList.toggle('hidden', empty);
    box.classList.toggle('stale', state.phase === 'stale');
    box.innerHTML =
        (state.phase === 'stale' ? '<div class="stale-note">Данные устарели — найди заново</div>' : '') +
        (empty ? '' : columns.headerHtml()) +
        state.tickets.map(rowHtml).join('') +
        Object.entries(state.errors)
            .map(([k, e]) => errorRowHtml(k, e))
            .join('');
    columns.bindResize(box);
    bindRows(box);
}

function bindRows(box) {
    const locked = rowsLocked();
    box.querySelectorAll('.row[data-key]').forEach((rowEl) => {
        const t = findTicket(rowEl.dataset.key);
        if (!t) return;
        const cb = rowEl.querySelector('input.cb');
        if (cb)
            cb.onchange = () => {
                t.selected = cb.checked;
                rowEl.classList.toggle('off', !t.selected);
                renderControls();
                renderChrome();
            };
        rowEl.querySelector('[data-act="pick"]').onclick = (e) => {
            e.stopPropagation();
            openRowPicker(t, e.currentTarget);
        };
        const reset = rowEl.querySelector('[data-act="reset"]');
        if (reset)
            reset.onclick = (e) => {
                e.stopPropagation();
                setOverride(t, undefined);
                renderList();
            };
        const retry = rowEl.querySelector('[data-act="retry"]');
        if (retry)
            retry.onclick = (e) => {
                e.stopPropagation();
                onRetry(t);
            };
        rowEl.onclick = (e) => {
            if (locked || e.target.closest('input,button,a')) return;
            onRowClick(t.key, e);
        };
    });
}

// ── ручная смена статуса ────────────────────────────────────────────────────
function openRowPicker(t, anchor) {
    openPicker(
        anchor,
        {
            title: `${t.key} · из «${t.status}»`,
            statuses: t.statuses,
            ruleTarget: t.target,
            effective: effectiveTarget(t),
            showSteps: true,
            emptyHint: 'тип не описан в workflow_matrix.json',
        },
        (value) => {
            setOverride(t, value);
            renderList();
        },
    );
}

export function onRowClick(key, e) {
    if (state.phase !== 'review') return;
    const keys = state.tickets.map((t) => t.key);
    if (e.shiftKey && state.anchor) {
        const a = keys.indexOf(state.anchor);
        const b = keys.indexOf(key);
        state.selection = new Set(keys.slice(Math.min(a, b), Math.max(a, b) + 1));
    } else if (e.ctrlKey || e.metaKey) {
        if (state.selection.has(key)) state.selection.delete(key);
        else state.selection.add(key);
        state.anchor = key;
    } else {
        // как в Проводнике: обычный клик выделяет одну строку
        state.selection = new Set([key]);
        state.anchor = key;
    }
    renderList();
    renderBulk();
    renderChrome();
}

export function clearSelection() {
    state.selection = new Set();
    state.anchor = null;
    renderList();
    renderBulk();
    renderChrome();
}

// Массовые действия — кнопки панели инструментов, активные при выделении.
export function renderBulk() {
    const off = state.phase !== 'review' || state.selection.size === 0;
    ['bulk-move', 'bulk-skip', 'bulk-reset'].forEach((id) => ($(id).disabled = off));
}

export function applyBulk(value) {
    for (const t of state.tickets) if (state.selection.has(t.key)) setOverride(t, value);
    renderList();
    renderChrome();
}

function openBulkPicker(anchor) {
    const sel = state.tickets.filter((t) => state.selection.has(t.key));
    openPicker(
        anchor,
        {
            title: `Выделено ${sel.length}`,
            statuses: commonStatuses(sel.map((t) => t.statuses)),
            effective: undefined,
            showSteps: false,
            emptyHint: 'нет общих статусов',
        },
        (value) => applyBulk(value),
    );
}

function onKeydown(e) {
    if (e.key !== 'Escape' || isPickerOpen() || !state.selection.size) return;
    if (!$('modal').classList.contains('hidden')) return;
    clearSelection();
}

// ── выполнение ──────────────────────────────────────────────────────────────
export function appendLog(line) {
    const log = $('log');
    $('log-panel').classList.remove('hidden');
    log.textContent += line + '\n';
    log.scrollTop = log.scrollHeight;
    const n = log.textContent.split('\n').length - 1;
    $('log-count').textContent = `${n} ${plural(n, ['строка', 'строки', 'строк'])}`;
}

export function ticketProgress(key, stage, result) {
    const t = findTicket(key);
    if (!t) return;
    if (stage === 'running') {
        t.progress = 'running';
    } else {
        t.progress = undefined;
        t.result = result;
    }
    renderList();
    renderChrome();
}

export function telegramProgress(stage) {
    if (stage === 'sending') {
        state.telegram = { sending: true };
        renderTelegram();
    }
}

const messageHtml = (message) => String(message || '').replace(/\n/g, '<br>');

export function previewHtml() {
    const sel = state.tickets.filter((t) => t.selected);
    return [`📋 На ${esc(state.env)} ${esc(state.release)}-rc${esc(state.rc)}:`, ...sel.map((t) => `<a>${esc(t.key)} - ${esc(t.summary)}</a>`)].join(
        '<br><br>',
    );
}

export function renderTelegram() {
    const b = $('tg-banner');
    const tg = state.telegram;
    if (!tg) {
        b.className = 'tg-banner hidden';
        b.innerHTML = '';
        return;
    }
    if (tg.sending) {
        b.className = 'tg-banner';
        b.innerHTML = '<span class="spinner"></span> Отправляю в Telegram…';
        return;
    }
    const showMsg = tg.message ? '<button class="link" id="btn-show-msg">Показать сообщение</button>' : '';
    if (tg.ok) {
        b.className = 'tg-banner ok';
        b.innerHTML = `<span class="big">✈</span><div><b>Сообщение отправлено в Telegram</b></div><span class="grow"></span>${showMsg}`;
    } else {
        b.className = 'tg-banner err';
        const resend = tg.message ? '<button class="btn" id="btn-resend">Повторить отправку</button>' : '';
        b.innerHTML =
            `<span class="big">⚠</span><div><b>Не отправлено в Telegram</b><br><small>${esc(tg.error)}</small></div>` +
            `<span class="grow"></span>${showMsg}${resend}`;
    }
    if ($('btn-show-msg')) $('btn-show-msg').onclick = () => showModal('Сообщение в Telegram', messageHtml(state.telegram.message));
    if ($('btn-resend')) $('btn-resend').onclick = onResend;
}

export async function onExecute() {
    const keys = state.tickets.filter((t) => t.selected).map((t) => t.key);
    if (!keys.length || state.phase !== 'review') return;
    closePicker();
    state.selection = new Set();
    state.anchor = null;
    state.phase = 'running';
    state.telegram = null;
    for (const t of state.tickets) {
        t.result = undefined;
        t.progress = undefined;
    }
    appendLog('── Выполнение ──');
    showBanner(null);
    render();

    let res;
    try {
        res = await api.execute(keys, state.env, state.release, state.rc, manualOverrides());
    } catch (e) {
        res = { error: String(e) };
    }
    if (res.error === 'busy') {
        state.phase = 'review';
        showBanner(esc(MESSAGES.busy));
        render();
        return;
    }
    if (res.error) {
        appendLog(`⚠ Ошибка выполнения: ${res.error}`);
        state.telegram = { ok: false, error: `Ошибка выполнения: ${res.error}`, message: null };
    } else {
        for (const r of res.results || []) {
            const t = findTicket(r.key);
            if (t) {
                t.progress = undefined;
                t.result = r;
            }
        }
        state.telegram = { ok: !!res.telegram_ok, error: res.telegram_error || '', message: res.message || null };
    }
    state.finishedAt = timeNow();
    state.phase = 'done';
    render();
}

export async function onRetry(t) {
    if (state.phase !== 'done') return;
    showBanner(null);
    const prev = t.result;
    t.result = undefined;
    t.progress = 'running';
    renderList();
    let res;
    try {
        res = await api.retry_ticket(t.key, effectiveTarget(t));
    } catch (e) {
        res = { key: t.key, ok: false, skipped: false, steps: 0, assignee: null, detail: String(e) };
    }
    t.progress = undefined;
    if (res.error === 'busy') {
        showBanner(esc(MESSAGES.busy));
        t.result = prev;
    } else {
        t.result = res;
    }
    render();
}

export async function onResend() {
    showBanner(null);
    $('btn-resend').disabled = true;
    let res;
    try {
        res = await api.resend_telegram();
    } catch (e) {
        res = { ok: false, error: String(e) };
    }
    if (res.error === 'busy') {
        showBanner(esc(MESSAGES.busy));
    } else {
        state.telegram = { ok: !!res.ok, error: res.error || '', message: res.message || state.telegram.message };
        appendLog(res.ok ? '✓ Отправлено со второй попытки' : '⚠ Снова ошибка: ' + res.error);
    }
    renderTelegram();
}

export function onNewRun() {
    const mode = state.mode;
    resetState();
    state.mode = mode;
    $('log').textContent = '';
    $('log-count').textContent = '';
    $('log-panel').classList.add('hidden');
    showBanner(null);
    render();
}

function toggleLog() {
    const collapsed = $('log-panel').classList.toggle('collapsed');
    $('btn-toggle-log').textContent = collapsed ? 'Развернуть' : 'Свернуть';
}

function onMainClick() {
    const action = $('btn-main').dataset.action;
    if (action === 'find') onFind();
    else if (action === 'execute') onExecute();
    else if (action === 'new-run') onNewRun();
}

// После сохранения правил: новые цели по правилам, ручные выборы остаются.
export function applyRetarget(rows) {
    if (state.phase !== 'review' && state.phase !== 'stale') return;
    for (const r of rows || []) {
        const t = findTicket(r.key);
        if (!t) continue;
        t.target = r.target;
        t.rule = r.rule;
        t.skipReason = r.skip_reason || null;
        setOverride(t, t.override); // совпал с новой целью — больше не ручной
    }
    render();
}

// ── панели окна: «Задачи», «Подробно», строка состояния, адрес ──────────────
function tasks() {
    const p = state.phase;
    const preview = { label: 'Показать сообщение', icon: 'msg', onClick: () => showModal('Превью сообщения', previewHtml()) };
    if (p === 'input' || p === 'stale') return [{ label: 'Найти тикеты', icon: 'find', onClick: onFind }];
    if (p === 'review') {
        const n = state.tickets.filter((t) => t.selected).length;
        return [
            ...(n ? [{ label: `Выполнить для отмеченных (${n})`, icon: 'run', onClick: onExecute }] : []),
            preview,
            ...(state.selection.size ? [{ label: 'Снять выделение', onClick: clearSelection }] : []),
        ];
    }
    if (p === 'done') {
        const msg = state.telegram?.message;
        return [
            { label: 'Новый прогон', icon: 'back', onClick: onNewRun },
            ...(msg ? [{ label: 'Показать сообщение', icon: 'msg', onClick: () => showModal('Сообщение в Telegram', messageHtml(msg)) }] : []),
        ];
    }
    return [];
}

function reasonText(t) {
    if (isManual(t)) return 'Цель выбрана вручную';
    if (t.skipReason) return SKIP_TEXT[t.skipReason]?.(t) ?? t.skipReason;
    return `Правило: ${t.rule}`;
}

export function detailsHtml() {
    if (!state.tickets.length) return '<p>Вставьте коммиты или выберите тег GitLab и нажмите «Найти тикеты».</p>';
    const sel = state.tickets.filter((t) => state.selection.has(t.key));
    if (sel.length > 1) return `<p>Выделено тикетов: ${sel.length}. Действия с ними — на панели инструментов.</p>`;
    if (!sel.length) return '<p>Выделите тикет, чтобы увидеть подробности.</p>';
    const t = sel[0];
    const eff = effectiveTarget(t);
    const step = eff !== null && eff !== t.status ? t.statuses.find((s) => s.status === eff) : null;
    const lines = [
        `<b>${esc(t.key)}</b>`,
        esc([t.type, ...t.components].filter(Boolean).join(' · ')),
        esc(reasonText(t)),
        step?.path ? `Путь: ${esc(step.path.join(' → '))}` : '',
        `Исполнитель: ${esc(assigns(t) ? t.assignee || 'некому назначить' : 'не меняется')}`,
    ];
    return `<p>${lines.filter(Boolean).join('<br>')}</p>`;
}

function statusText() {
    const p = state.phase;
    if (p === 'running') {
        const total = state.tickets.filter((t) => t.selected).length;
        return `Выполнено ${state.tickets.filter((t) => t.result).length} из ${total}`;
    }
    if (p === 'done') {
        const ran = state.tickets.filter((t) => t.result);
        return ran.length ? `Готово: ${ran.filter((t) => t.result.ok).length} из ${ran.length} без ошибок` : 'Выполнение прервано';
    }
    if (!state.tickets.length) return '';
    const sel = state.selection.size ? ` · выделено ${state.selection.size}` : '';
    return `Тикетов: ${state.tickets.length}${sel}`;
}

// Панели общие для всех разделов: пока «Запуск» скрыт, их не трогаем.
export function renderChrome() {
    if ($('screen-run').hidden) return;
    panes.setTasks(tasks());
    panes.setDetails(detailsHtml());
    panes.setStatus(statusText());
    const total = state.tickets.filter((t) => t.selected).length;
    panes.setProgress(state.phase === 'running' && total ? state.tickets.filter((t) => t.result).length / total : null);
    setAddress(state.title ? `Release Notify\\Запуск\\${state.env} ${state.title}` : 'Release Notify\\Запуск');
}

export function render() {
    renderHeader();
    renderControls();
    renderList();
    renderBulk();
    renderTelegram();
    renderChrome();
}

export function init(settings, nav = () => {}) {
    navigate = nav;
    columns.setWidths(settings.ticket_columns);
    const mode = settings.last_input_mode === 'gitlab' && settings.gitlab_ready ? 'gitlab' : 'manual';
    setMode(mode, { persist: false });
    document.querySelectorAll('#mode-seg [data-mode]').forEach((b) => (b.onclick = () => onModeClick(b.dataset.mode)));
    INPUT_IDS.forEach((id) => ($(id).oninput = markStale));
    $('btn-main').onclick = onMainClick;
    $('btn-preview').onclick = () => showModal('Превью сообщения', previewHtml());
    $('btn-copy-log').onclick = () => navigator.clipboard?.writeText($('log').textContent)?.catch?.(() => {});
    $('btn-toggle-log').onclick = toggleLog;
    $('bulk-move').onclick = (e) => openBulkPicker(e.currentTarget);
    $('bulk-skip').onclick = () => applyBulk(null);
    $('bulk-reset').onclick = () => applyBulk(undefined);
    $('btn-back').onclick = onNewRun;
    document.removeEventListener('keydown', onKeydown);
    document.addEventListener('keydown', onKeydown);
    render();
}
