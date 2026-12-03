export const $ = (id) => document.getElementById(id);

export const esc = (s) =>
    String(s ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');

// Компоненты версии могут быть буквенными (26.3.X-rc1). По правилу semver
// числовой компонент младше буквенного, буквенные сравниваются лексикографически.
const TAG_RE = /^v?([0-9A-Za-z]+)\.([0-9A-Za-z]+)\.([0-9A-Za-z]+)-rc([0-9A-Za-z]+)$/;

export function versionKey(tag) {
    const m = String(tag).match(TAG_RE);
    return m ? m.slice(1, 5).map((p) => (/^\d+$/.test(p) ? [0, Number(p), ''] : [1, 0, p])) : null;
}

// Сравнивает только разбираемые теги (оба versionKey !== null).
export function compareTags(a, b) {
    const ka = versionKey(a),
        kb = versionKey(b);
    if (!ka || !kb) return (ka ? -1 : 0) - (kb ? -1 : 0);
    for (let i = 0; i < ka.length; i++) {
        if (ka[i][0] !== kb[i][0]) return ka[i][0] - kb[i][0];
        if (ka[i][1] !== kb[i][1]) return ka[i][1] - kb[i][1];
        if (ka[i][2] !== kb[i][2]) return ka[i][2] < kb[i][2] ? -1 : 1;
    }
    return 0;
}

export function sortTagsDesc(tags) {
    const parsed = tags.filter((t) => versionKey(t));
    const rest = tags.filter((t) => !versionKey(t));
    return [...parsed.sort((a, b) => compareTags(b, a)), ...rest];
}

export function parseTag(tag) {
    const m = String(tag ?? '').match(/^v?(.*?)-rc(.+)$/);
    return m ? { release: m[1], rc: m[2] } : { release: String(tag ?? ''), rc: '' };
}

export function initials(login) {
    const parts = String(login || '')
        .split(/[.\-_\s]+/)
        .filter(Boolean);
    if (!parts.length) return '';
    if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
    return (parts[0][0] + parts[1][0]).toUpperCase();
}

export function plural(n, [one, few, many]) {
    const m10 = n % 10,
        m100 = n % 100;
    if (m10 === 1 && m100 !== 11) return one;
    if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return few;
    return many;
}

export const timeNow = () => new Date().toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
