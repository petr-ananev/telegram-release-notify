import { $ } from './util.js';

export function showModal(title, html) {
    $('modal-title').textContent = title;
    $('modal-body').innerHTML = html;
    $('modal-body')
        .querySelectorAll('a')
        .forEach((a) => (a.onclick = (e) => e.preventDefault()));
    $('modal').classList.remove('hidden');
}

export function closeModal() {
    $('modal').classList.add('hidden');
}

const onKeydown = (e) => {
    if (e.key !== 'Escape' || $('modal').classList.contains('hidden')) return;
    closeModal();
    e.stopImmediatePropagation();
};

export function initModal() {
    $('modal-close').onclick = closeModal;
    $('modal-ok').onclick = closeModal;
    $('modal').onclick = (e) => {
        if (e.target.id === 'modal') closeModal();
    };
    document.removeEventListener('keydown', onKeydown);
    document.addEventListener('keydown', onKeydown);
}
