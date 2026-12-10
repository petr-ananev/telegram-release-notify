import { api } from './api.js';

// Колонки списка тикетов: ширины — доли (fr) с суммой 1, поэтому при изменении
// окна колонки масштабируются пропорционально. Чекбокс и исполнитель — фиксированные.
export const COLS = ['key', 'task', 'flow', 'why'];
export const DEFAULTS = { key: 0.127, task: 0.334, flow: 0.331, why: 0.208 };
export const MIN_PX = { key: 70, task: 140, flow: 220, why: 90 };
// чекбокс 18 + исполнитель 128 + 5 зазоров по 8 + паддинги строки 2×6 + рамка списка 2×1
const FIXED_PX = 18 + 128 + 5 * 8 + 12 + 2;

let fr = { ...DEFAULTS };

const complete = (w) => w && COLS.every((c) => typeof w[c] === 'number' && w[c] > 0);

export function setWidths(saved) {
    fr = complete(saved) ? { ...saved } : { ...DEFAULTS };
}

export const widths = () => ({ ...fr });

export const template = (w = fr) =>
    `18px minmax(0, ${w.key}fr) minmax(0, ${w.task}fr) minmax(0, ${w.flow}fr) 128px minmax(0, ${w.why}fr)`;

// Перенос ширины между соседями a|b: a растёт на dx, b сужается на dx (и наоборот),
// не уже MIN_PX у обоих. avail — ширина, которую делят колонки (px).
export function resizePair(w, a, b, dx, avail) {
    if (!(avail > 0)) return { ...w };
    const pa = w[a] * avail;
    const pb = w[b] * avail;
    const lo = Math.min(0, MIN_PX[a] - pa);
    const hi = Math.max(0, pb - MIN_PX[b]);
    const d = Math.max(lo, Math.min(hi, dx));
    return { ...w, [a]: (pa + d) / avail, [b]: (pb - d) / avail };
}

export const headerHtml = () =>
    '<div class="row head">' +
    '<span></span>' +
    '<span data-col="key">Ключ</span>' +
    '<span data-col="task"><i class="rz" data-l="key" data-r="task" title="Двойной клик — ширины по умолчанию"></i>Задача</span>' +
    '<span data-col="flow"><i class="rz" data-l="task" data-r="flow" title="Двойной клик — ширины по умолчанию"></i>Статус → цель</span>' +
    '<span>Исполнитель</span>' +
    '<span data-col="why"><i class="rz" data-l="flow" data-r="why" title="Двойной клик — ширины по умолчанию"></i>Правило</span>' +
    '</div>';

const round = (w) => Object.fromEntries(COLS.map((c) => [c, Math.round(w[c] * 10000) / 10000]));

function persist() {
    api.set_ui_prefs({ ticket_columns: round(fr) }).catch((e) => console.error('set_ui_prefs failed', e));
}

export function apply(list) {
    list.style.setProperty('--cols', template());
}

export function bindResize(list) {
    apply(list);
    list.querySelectorAll('.row.head .rz').forEach((rz) => {
        const { l: a, r: b } = rz.dataset;
        rz.ondblclick = () => {
            fr = { ...DEFAULTS };
            apply(list);
            persist();
        };
        rz.onpointerdown = (e) => {
            e.preventDefault();
            const start = { ...fr };
            const avail = list.clientWidth - FIXED_PX;
            const x0 = e.clientX;
            rz.classList.add('drag');
            document.body.classList.add('col-resizing');
            const move = (ev) => {
                fr = resizePair(start, a, b, ev.clientX - x0, avail);
                apply(list);
            };
            const up = () => {
                rz.classList.remove('drag');
                document.body.classList.remove('col-resizing');
                window.removeEventListener('pointermove', move);
                window.removeEventListener('pointerup', up);
                fr = round(fr);
                apply(list);
                persist();
            };
            window.addEventListener('pointermove', move);
            window.addEventListener('pointerup', up);
        };
    });
}
