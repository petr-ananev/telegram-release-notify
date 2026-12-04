import { api } from './api.js';
import { $, esc, initials, timeNow } from './util.js';

const FIELDS = {
    bot_token: 's-bot-token',
    chat_id: 's-chat-id',
    telegram_proxy: 's-proxy',
    jira_host: 's-jira-host',
    jira_username: 's-jira-user',
    jira_password: 's-jira-pass',
    gitlab_host: 's-gitlab-host',
    gitlab_token: 's-gitlab-token',
    gitlab_project: 's-gitlab-project',
};
const SECRETS = new Set(['jira_password', 'gitlab_token']);
const REQUIRED = {
    telegram: ['bot_token', 'chat_id'],
    jira: ['jira_host', 'jira_username', 'jira_password'],
    gitlab: ['gitlab_host', 'gitlab_token', 'gitlab_project'],
};
const SERVICE_OF = {
    bot_token: 'telegram',
    chat_id: 'telegram',
    telegram_proxy: 'telegram',
    jira_host: 'jira',
    jira_username: 'jira',
    jira_password: 'jira',
    gitlab_host: 'gitlab',
    gitlab_token: 'gitlab',
    gitlab_project: 'gitlab',
};
const LABELS = { off: 'не настроено', unknown: 'не проверено', ok: 'подключено', error: 'ошибка' };

const checks = { telegram: null, jira: null, gitlab: null };
let testers = [];
let lead = '';
let saved = null;
const gen = { telegram: 0, jira: 0, gitlab: 0 };

export function fillForm(s) {
    for (const [key, id] of Object.entries(FIELDS)) $(id).value = s[key] ?? '';
    testers = [...(s.qa_testers || [])];
    lead = s.qa_lead || '';
    renderChips();
    renderLead();
}

export function collectForm() {
    const out = {};
    for (const [key, id] of Object.entries(FIELDS)) {
        out[key] = SECRETS.has(key) ? $(id).value : $(id).value.trim();
    }
    out.qa_lead = lead;
    out.qa_testers = [...testers];
    return out;
}

export function connState(service, form = collectForm()) {
    if (REQUIRED[service].some((k) => !form[k])) return 'off';
    const c = checks[service];
    if (!c) return 'unknown';
    return c.ok ? 'ok' : 'error';
}

export function renderConnStates() {
    const form = collectForm();
    for (const svc of Object.keys(checks)) {
        const st = connState(svc, form);
        const label = st === 'off' && svc === 'gitlab' ? 'не обязательно' : LABELS[st];
        const badge = $('badge-' + svc);
        badge.dataset.state = st;
        badge.textContent = label;
        const side = $('side-conn-' + svc);
        side.dataset.state = st;
        side.querySelector('b').textContent = label;
        const c = checks[svc];
        $('check-' + svc).textContent = c && st !== 'off' ? (c.ok ? `проверено в ${c.at}` : `${c.error} · ${c.at}`) : '';
    }
}

export const isDirty = () => JSON.stringify(collectForm()) !== JSON.stringify(saved);

export function renderDirty() {
    const dirty = isDirty();
    document
        .querySelectorAll('.nav-item[data-screen="connections"], .nav-item[data-screen="team"]')
        .forEach((n) => n.classList.toggle('dirty', dirty));
}

const chipHtml = (login, i = 0) =>
    `<span class="chip-user" data-login="${esc(login)}"><span class="av">${esc(initials(login))}</span>${esc(login)}` +
    `<button type="button" class="chip-x" data-i="${i}">✕</button></span>`;

function renderChips() {
    $('testers-chips').innerHTML = testers.map(chipHtml).join('');
    $('testers-chips')
        .querySelectorAll('.chip-x')
        .forEach(
            (x) =>
                (x.onclick = () => {
                    testers.splice(Number(x.dataset.i), 1);
                    renderChips();
                    renderDirty();
                }),
        );
}

// QA-лид — один чип; поле ввода видно, только пока лид не задан.
function renderLead() {
    $('lead-chip').innerHTML = lead ? chipHtml(lead) : '';
    $('lead-chip').hidden = !lead;
    $('s-lead').hidden = !!lead;
    const x = $('lead-chip').querySelector('.chip-x');
    if (x) {
        x.onclick = () => {
            lead = '';
            renderLead();
            renderDirty();
            $('s-lead').focus();
        };
    }
}

export function setLead(raw) {
    const login = raw.split(',')[0].trim();
    if (!login) return;
    lead = login;
    renderLead();
    renderDirty();
}

export function addTesters(raw) {
    for (const login of raw
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean)) {
        if (!testers.includes(login)) testers.push(login);
    }
    renderChips();
    renderDirty();
}

export function showSettingsBanner(text) {
    const b = $('settings-banner');
    b.classList.toggle('hidden', !text);
    b.textContent = text || '';
}

export async function save() {
    const form = collectForm();
    let res;
    try {
        res = await api.save_settings(form);
    } catch (e) {
        showSettingsBanner('Не удалось сохранить: ' + e);
        return { valid: false };
    }
    saved = form;
    renderDirty();
    showSettingsBanner(res.valid ? null : 'Не хватает обязательных полей: Telegram (token, chat id) и JIRA (хост, логин, пароль).');
    return res;
}

export function cancel() {
    if (!saved) return;
    const cur = collectForm();
    for (const svc of Object.keys(checks)) {
        if (REQUIRED[svc].concat(svc === 'telegram' ? ['telegram_proxy'] : []).some((k) => cur[k] !== saved[k])) {
            checks[svc] = null;
            gen[svc]++;
        }
    }
    fillForm(saved);
    renderConnStates();
    renderDirty();
}

export async function testService(svc) {
    const btn = $('btn-test-' + svc);
    btn.disabled = true;
    const g = gen[svc];
    try {
        const res = await api['test_' + svc](collectForm());
        if (g === gen[svc]) checks[svc] = { ok: !!res.ok, error: res.error || '', at: timeNow() };
    } catch (e) {
        if (g === gen[svc]) checks[svc] = { ok: false, error: String(e), at: timeNow() };
    } finally {
        btn.disabled = false;
        renderConnStates();
    }
}

export function init(settings) {
    for (const k of Object.keys(checks)) checks[k] = null;
    fillForm(settings);
    saved = collectForm();
    for (const [key, id] of Object.entries(FIELDS)) {
        $(id).oninput = () => {
            if (SERVICE_OF[key]) {
                checks[SERVICE_OF[key]] = null;
                gen[SERVICE_OF[key]]++;
            }
            renderConnStates();
            renderDirty();
        };
    }
    $('testers-input').onkeydown = (e) => {
        if (e.key === 'Enter' || e.key === ',') {
            e.preventDefault();
            addTesters(e.target.value);
            e.target.value = '';
        }
    };
    $('testers-input').onblur = (e) => {
        if (e.target.value.trim()) {
            addTesters(e.target.value);
            e.target.value = '';
        }
    };
    $('s-lead').onkeydown = (e) => {
        if (e.key === 'Enter' || e.key === ',') {
            e.preventDefault();
            setLead(e.target.value);
            e.target.value = '';
        }
    };
    $('s-lead').onblur = (e) => {
        if (e.target.value.trim()) setLead(e.target.value);
        e.target.value = '';
    };
    document.querySelectorAll('.eye').forEach(
        (b) =>
            (b.onclick = () => {
                const input = $(b.dataset.target);
                input.type = input.type === 'password' ? 'text' : 'password';
            }),
    );
    for (const svc of Object.keys(checks)) $('btn-test-' + svc).onclick = () => testService(svc);
    document.querySelectorAll('[data-action="settings-save"]').forEach((b) => (b.onclick = save));
    document.querySelectorAll('[data-action="settings-cancel"]').forEach((b) => (b.onclick = cancel));
    renderConnStates();
    renderDirty();
}
