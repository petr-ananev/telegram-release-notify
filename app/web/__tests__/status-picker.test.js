import { describe, expect, it, vi } from 'vitest';
import { closePicker, commonStatuses, isPickerOpen, openPicker } from '../js/status-picker.js';

const $ = (id) => document.getElementById(id);
const STATUSES = [
    { status: 'Review', steps: 1, path: ['In Progress', 'Review'] },
    { status: 'Testing', steps: 2, path: ['In Progress', 'Review', 'Testing'] },
    { status: 'Open', steps: null, path: null },
];

function open(opts = {}) {
    const onPick = vi.fn();
    const anchor = document.createElement('button');
    document.body.appendChild(anchor);
    openPicker(
        anchor,
        {
            title: 'T-1 · из «In Progress»',
            statuses: STATUSES,
            ruleTarget: 'Testing',
            effective: 'Testing',
            showSteps: true,
            emptyHint: 'тип не описан',
            ...opts,
        },
        onPick,
    );
    return onPick;
}
const opts = () => [...$('status-popover').querySelectorAll('.opt[data-status]')];

describe('status picker', () => {
    it('renders statuses, rule tag, selection and unreachable', () => {
        open();
        expect($('status-popover').classList.contains('hidden')).toBe(false);
        expect(opts().map((o) => o.dataset.status)).toEqual(['Review', 'Testing', 'Open', '']);
        expect(opts()[0].textContent).toContain('1 шаг');
        expect(opts()[1].querySelector('.tag').textContent).toBe('правило');
        expect(opts()[1].classList.contains('sel')).toBe(true);
        expect(opts()[2].disabled).toBe(true);
        expect(opts()[2].textContent).toContain('нет пути');
    });

    it('picking a status calls back and closes', () => {
        const onPick = open();
        opts()[0].click();
        expect(onPick).toHaveBeenCalledWith('Review');
        expect($('status-popover').classList.contains('hidden')).toBe(true);
    });

    it('«Не менять» returns null and is marked when effective is null', () => {
        const onPick = open({ effective: null });
        const skip = opts().at(-1);
        expect(skip.classList.contains('sel')).toBe(true);
        skip.click();
        expect(onPick).toHaveBeenCalledWith(null);
    });

    it('shows the hint when there are no statuses', () => {
        open({ statuses: [] });
        expect($('status-popover').textContent).toContain('тип не описан');
        expect(opts().map((o) => o.dataset.status)).toEqual(['']);
    });

    it('hover shows the transition path', () => {
        open();
        opts()[1].dispatchEvent(new MouseEvent('mouseenter'));
        expect($('picker-path').textContent).toBe('In Progress → Review → Testing');
    });

    it('hides step counts when showSteps is false', () => {
        open({ showSteps: false });
        expect(opts()[0].textContent).not.toContain('шаг');
    });

    it('closes on Escape and on outside mousedown', () => {
        open();
        document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
        expect($('status-popover').classList.contains('hidden')).toBe(true);
        open();
        document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
        expect($('status-popover').classList.contains('hidden')).toBe(true);
    });

    it('closePicker is safe when nothing is open', () => {
        expect(() => closePicker()).not.toThrow();
    });
});

describe('commonStatuses', () => {
    it('intersects reachable statuses by name, sorted', () => {
        const a = [
            { status: 'Testing', steps: 2, path: [] },
            { status: 'Review', steps: 1, path: [] },
            { status: 'Open', steps: null, path: null },
        ];
        const b = [
            { status: 'Review', steps: 3, path: [] },
            { status: 'Testing', steps: 1, path: [] },
            { status: 'Open', steps: 1, path: [] },
        ];
        expect(commonStatuses([a, b]).map((s) => s.status)).toEqual(['Review', 'Testing']);
        expect(commonStatuses([])).toEqual([]);
    });
});

describe('picker robustness', () => {
    it('places above the anchor near the viewport bottom', () => {
        window.innerHeight = 720;
        Object.defineProperty($('status-popover'), 'offsetHeight', { configurable: true, value: 200 });
        const onPick = vi.fn();
        const anchor = document.createElement('button');
        document.body.appendChild(anchor);
        anchor.getBoundingClientRect = () => ({ left: 10, right: 50, top: 690, bottom: 710, width: 40, height: 20 });
        openPicker(anchor, { title: 'T', statuses: STATUSES, effective: 'Testing' }, onPick);
        expect(parseFloat($('status-popover').style.top)).toBe(690 - 6 - 200);
    });

    it('clears the path on mouseleave', () => {
        open();
        opts()[1].dispatchEvent(new MouseEvent('mouseenter'));
        expect($('picker-path').textContent).not.toBe('');
        opts()[1].dispatchEvent(new MouseEvent('mouseleave'));
        expect($('picker-path').textContent).toBe('');
    });

    it('closes on scroll', () => {
        open();
        document.dispatchEvent(new Event('scroll'));
        expect($('status-popover').classList.contains('hidden')).toBe(true);
    });

    it('closes on outside mousedown but not on anchor child', () => {
        open();
        const anchor = document.body.lastElementChild;
        const child = document.createElement('span');
        anchor.appendChild(child);
        child.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
        expect($('status-popover').classList.contains('hidden')).toBe(false);
    });

    it('isPickerOpen is false without the popover element', () => {
        $('status-popover').remove();
        expect(isPickerOpen()).toBe(false);
    });
});
