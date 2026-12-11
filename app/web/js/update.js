// Блок версии в сайдбаре: проверка релиза на GitHub и самообновление (api.check_update / install_update).
import { api } from './api.js';
import { $ } from './util.js';

const REASONS = {
    source: 'запущено из исходников — обновляйте через git pull',
    not_bundle: 'приложение запущено не из .app',
    translocated: 'перенесите приложение в «Программы» и запустите оттуда',
    readonly: 'нет прав на запись в папку приложения',
    unsupported: 'для этой системы нет сборки',
    no_asset: 'в релизе нет сборки для этой системы',
    size: 'файл скачался не полностью',
    bad_archive: 'архив релиза повреждён',
};

let release = null; // последний успешный ответ check_update
let installing = false;

function show({ msg = '', install = false, link = null, linkText = '' } = {}) {
    $('update-msg').textContent = msg;
    $('update-msg').hidden = !msg;
    $('update-install').hidden = !install;
    $('update-page').hidden = !link;
    if (link) {
        $('update-page').href = link;
        $('update-page').textContent = linkText;
    }
    $('update-actions').hidden = !install && !link;
}

function lock(on) {
    $('update-install').disabled = on;
    $('update-check').disabled = on;
}

function offer(r) {
    if (r.can_install) show({ msg: `Доступна ${r.latest}`, install: true, link: r.url, linkText: 'что нового' });
    else show({ msg: `Доступна ${r.latest}: ${REASONS[r.reason] || r.reason}`, link: r.url, linkText: 'скачать' });
}

export async function check({ manual = false } = {}) {
    if (installing) return;
    $('update-check').disabled = true;
    if (manual) show({ msg: 'Проверяю…' });
    let r;
    try {
        r = await api.check_update();
    } catch (e) {
        r = { error: e?.message || String(e) };
    }
    $('update-check').disabled = false;
    if (!r || r.error || !r.latest) {
        // на старте молчим: нет сети — не повод отвлекать
        show(manual ? { msg: `Не удалось проверить: ${r?.error || 'нет ответа'}` } : {});
        return;
    }
    release = r;
    if (r.newer || (manual && r.dev)) offer(r);
    else show(manual ? { msg: 'Установлена последняя версия' } : {});
}

async function install() {
    installing = true;
    lock(true);
    show({ msg: 'Скачиваю…', install: true });
    let r;
    try {
        r = await api.install_update();
    } catch (e) {
        r = { ok: false, error: e?.message || String(e) };
    }
    if (r?.ok) {
        show({ msg: 'Перезапуск…', install: true });
        return; // окно закроет Python, кнопки остаются заблокированными
    }
    installing = false;
    lock(false);
    if (r?.error === 'busy') {
        show({ msg: 'Дождитесь окончания текущей операции', install: true, link: release?.url, linkText: 'что нового' });
        return;
    }
    show({
        msg: `Не удалось обновить: ${REASONS[r?.reason] || r?.error || 'неизвестная ошибка'}`,
        install: !!release?.can_install,
        link: r?.url || release?.url,
        linkText: 'скачать вручную',
    });
}

// Python шлёт проценты скачивания через evaluate_js.
export function progress(pct) {
    if (installing) $('update-msg').textContent = `Скачиваю… ${pct}%`;
}

export function init(version) {
    release = null;
    installing = false;
    $('update-version').textContent = version || 'dev';
    $('update-check').onclick = () => check({ manual: true });
    $('update-install').onclick = install;
    lock(false);
    show();
    return check();
}
