import { $, esc } from './util.js';

// Общие части окна в стиле Проводника XP: блок «Задачи» и «Подробно» на панели слева,
// текст в строке состояния. Содержимое задаёт текущий раздел.

/** items: [{ label, onClick, icon? }]; пустой список прячет блок «Задачи». */
export function setTasks(items) {
    const box = $('task-actions');
    $('task-actions-panel').hidden = !items.length;
    box.innerHTML = items
        .map((t, i) => `<button type="button" class="task" data-i="${i}">${t.icon ? `<i class="ic ic-${t.icon}"></i>` : ''}${esc(t.label)}</button>`)
        .join('');
    box.querySelectorAll('.task').forEach((b) => (b.onclick = () => items[Number(b.dataset.i)].onClick()));
}

export function setDetails(html) {
    $('task-details').innerHTML = html;
}

export function setStatus(text) {
    $('status-text').textContent = text;
}

/** Индикатор хода выполнения в строке состояния; null — спрятать. */
export function setProgress(fraction) {
    const cell = $('status-prog');
    cell.classList.toggle('hidden', fraction === null);
    if (fraction !== null) cell.querySelector('i').style.width = `${Math.round(Math.max(0, Math.min(1, fraction)) * 100)}%`;
}
