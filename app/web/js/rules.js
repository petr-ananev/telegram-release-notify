import { api } from './api.js';
import { $, esc } from './util.js';

// Временный экран «только чтение»; заменяется в фиче «Настраиваемые правила».
export async function init() {
    const r = await api.get_rules();
    $('rules-body').innerHTML =
        r.rules.map((x) => `<tr><td>${esc(x.type)}</td><td><span class="pill">${esc(x.status)}</span></td></tr>`).join('') +
        `<tr><td class="muted">остальные типы</td><td><span class="pill">${esc(r.default)}</span></td></tr>`;
    $('rules-qa').textContent = 'Исполнитель меняется для статусов: ' + r.qa_statuses.join(', ');
}
