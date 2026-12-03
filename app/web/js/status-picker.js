import { $, esc, plural } from './util.js';

let onDocKey = null;
let onDocDown = null;
let onDocScroll = null;

export function closePicker() {
    const pop = $('status-popover');
    if (pop) pop.classList.add('hidden');
    if (onDocKey) document.removeEventListener('keydown', onDocKey);
    if (onDocDown) document.removeEventListener('mousedown', onDocDown);
    if (onDocScroll) document.removeEventListener('scroll', onDocScroll, true);
    onDocKey = onDocDown = onDocScroll = null;
}

export const isPickerOpen = () => {
    const pop = $('status-popover');
    return !!pop && !pop.classList.contains('hidden');
};

function optionHtml(s, { ruleTarget, effective, showSteps }) {
    const unreachable = s.steps === null;
    const sel = s.status === effective;
    const right = unreachable ? 'нет пути' : showSteps ? `${s.steps} ${plural(s.steps, ['шаг', 'шага', 'шагов'])}` : '';
    const path = s.path ? ` data-path="${esc(s.path.join(' → '))}"` : '';
    return (
        `<button class="opt${sel ? ' sel' : ''}" data-status="${esc(s.status)}"${path}${unreachable ? ' disabled' : ''}>` +
        `<span class="ck">${sel ? '✓' : ''}</span><span class="nm">${esc(s.status)}</span>` +
        `${s.status === ruleTarget ? '<span class="tag">правило</span>' : ''}<span class="path">${right}</span></button>`
    );
}

/**
 * statuses: [{status, steps|null, path|null}]; effective: string | null | undefined.
 * onPick(value): value — статус или null («Не менять»).
 */
export function openPicker(anchorEl, { title, statuses, ruleTarget = null, effective, showSteps = true, emptyHint = '' }, onPick) {
    closePicker();
    const pop = $('status-popover');
    pop.innerHTML =
        `<div class="ph">${esc(title)}</div>` +
        statuses.map((s) => optionHtml(s, { ruleTarget, effective, showSteps })).join('') +
        (statuses.length ? '' : `<div class="foot">${esc(emptyHint)}</div>`) +
        `<hr><button class="opt${effective === null ? ' sel' : ''}" data-status="">` +
        `<span class="ck">${effective === null ? '✓' : ''}</span><span class="nm">Не менять статус</span>` +
        `<span class="path">только в сообщение</span></button>` +
        `<div class="foot" id="picker-path"></div>`;

    pop.querySelectorAll('.opt[data-status]').forEach((btn) => {
        btn.onclick = (e) => {
            e.stopPropagation();
            const value = btn.dataset.status === '' ? null : btn.dataset.status;
            closePicker();
            onPick(value);
        };
        btn.addEventListener('mouseenter', () => {
            $('picker-path').textContent = btn.dataset.path || '';
        });
        btn.addEventListener('mouseleave', () => {
            $('picker-path').textContent = '';
        });
    });

    const rect = anchorEl.getBoundingClientRect();
    pop.style.left = `${Math.max(8, Math.min(rect.left, window.innerWidth - 316))}px`;
    pop.classList.remove('hidden');
    const h = pop.offsetHeight;
    const below = rect.bottom + 6;
    pop.style.top = `${below + h > window.innerHeight - 8 ? Math.max(8, rect.top - 6 - h) : below}px`;

    onDocKey = (e) => {
        if (e.key === 'Escape') closePicker();
    };
    onDocDown = (e) => {
        if (!pop.contains(e.target) && !anchorEl.contains(e.target)) closePicker();
    };
    document.addEventListener('keydown', onDocKey);
    onDocScroll = () => closePicker();
    document.addEventListener('mousedown', onDocDown);
    document.addEventListener('scroll', onDocScroll, true);
}

export function commonStatuses(lists) {
    if (!lists.length) return [];
    const sets = lists.map((l) => new Set(l.filter((s) => s.steps !== null).map((s) => s.status)));
    return [...sets[0]]
        .filter((s) => sets.every((set) => set.has(s)))
        .sort()
        .map((status) => ({ status, steps: 0, path: null }));
}
