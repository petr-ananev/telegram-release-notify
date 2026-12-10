import { describe, expect, it } from 'vitest';
import { closeModal, initModal, showModal } from '../js/modal.js';

const hidden = () => document.getElementById('modal').classList.contains('hidden');

describe('modal', () => {
    it('shows title and body', () => {
        showModal('Заголовок', '<p>тело</p>');
        expect(hidden()).toBe(false);
        expect(document.getElementById('modal-title').textContent).toBe('Заголовок');
        expect(document.getElementById('modal-body').innerHTML).toBe('<p>тело</p>');
    });
    it('close button hides it', () => {
        initModal();
        showModal('t', 'x');
        document.getElementById('modal-close').click();
        expect(hidden()).toBe(true);
    });
    it('the OK button hides it', () => {
        initModal();
        showModal('t', 'x');
        document.getElementById('modal-ok').click();
        expect(hidden()).toBe(true);
    });
    it('Esc hides it', () => {
        initModal();
        initModal();
        showModal('t', 'x');
        document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
        expect(hidden()).toBe(true);
        closeModal();
    });
    it('links in body do not navigate', () => {
        showModal('t', '<a href="https://example.com">l</a>');
        const ev = new MouseEvent('click', { bubbles: true, cancelable: true });
        document.querySelector('#modal-body a').dispatchEvent(ev);
        expect(ev.defaultPrevented).toBe(true);
    });
});
