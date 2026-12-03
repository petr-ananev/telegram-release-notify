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

export function initModal() {
    $('modal-close').onclick = closeModal;
    $('modal').onclick = (e) => {
        if (e.target.id === 'modal') closeModal();
    };
}
