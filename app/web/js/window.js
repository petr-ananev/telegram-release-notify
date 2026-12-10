import { api } from './api.js';
import { $ } from './util.js';

// Рамка окна в стиле XP: окно без системной рамки, заголовок и кнопки рисует страница.
// Перетаскивание — за #titlebar (класс pywebview-drag-region), размер — уголком в строке состояния.

export function setTitle(screenName, address) {
    const title = `Release Notify — ${screenName}`;
    $('win-title').textContent = title;
    document.title = title;
    $('addr-text').textContent = address;
}

export function setAddress(address) {
    $('addr-text').textContent = address;
}

const setMaximized = (on) => $('app-window').classList.toggle('maximized', !!on);

async function toggleMaximize() {
    try {
        setMaximized((await api.window_toggle_maximize()).maximized);
    } catch (e) {
        console.error('window_toggle_maximize failed', e);
    }
}

// У окна без рамки нет системных ручек: размер меняется уголком, как в строке состояния XP.
function bindGrip(grip) {
    grip.onpointerdown = async (e) => {
        e.preventDefault();
        const x0 = e.clientX;
        const y0 = e.clientY;
        let start = null; // размер окна в момент нажатия; до ответа api движения игнорируются
        let active = true;
        let frame = 0;
        const move = (ev) => {
            cancelAnimationFrame(frame);
            frame = requestAnimationFrame(() => {
                if (active && start) api.window_resize(start.width + ev.clientX - x0, start.height + ev.clientY - y0).catch(() => {});
            });
        };
        const up = () => {
            active = false;
            cancelAnimationFrame(frame);
            window.removeEventListener('pointermove', move);
            window.removeEventListener('pointerup', up);
        };
        window.addEventListener('pointermove', move);
        window.addEventListener('pointerup', up);
        try {
            start = await api.window_size();
        } catch {
            up();
        }
    };
}

export function init() {
    // Python сообщает о развёртывании/восстановлении не через наши кнопки (Win+↑, панель задач)
    window.windowState = setMaximized;
    $('win-min').onclick = () => api.window_minimize().catch(() => {});
    $('win-max').onclick = toggleMaximize;
    $('win-close').onclick = () => api.window_close().catch(() => {});
    $('titlebar').ondblclick = (e) => {
        if (!e.target.closest('button')) toggleMaximize();
    };
    bindGrip($('size-grip'));
}
