import { describe, expect, it } from 'vitest';
import { compareTags, esc, initials, parseTag, plural, sortTagsDesc, versionKey } from '../js/util.js';

describe('esc', () => {
    it('escapes html and quotes', () => {
        expect(esc('<a href="x">&</a>')).toBe('&lt;a href=&quot;x&quot;&gt;&amp;&lt;/a&gt;');
    });
    it('escapes single quotes', () => {
        expect(esc("it's")).toBe('it&#39;s');
    });
    it('treats null/undefined as empty', () => {
        expect(esc(null)).toBe('');
        expect(esc(undefined)).toBe('');
    });
});

describe('tags', () => {
    it('versionKey parses letter components and v-prefix', () => {
        expect(versionKey('v26.3.X-rc1')).toEqual([
            [0, 26, ''],
            [0, 3, ''],
            [1, 0, 'X'],
            [0, 1, ''],
        ]);
        expect(versionKey('latest')).toBeNull();
    });
    it('compareTags orders rc numerically and letters after digits', () => {
        expect(compareTags('1.0.0-rc10', '1.0.0-rc9')).toBeGreaterThan(0);
        expect(compareTags('26.3.X-rc1', '26.3.9-rc1')).toBeGreaterThan(0);
        expect(compareTags('1.0.0-rc1', '1.0.0-rc1')).toBe(0);
    });
    it('sortTagsDesc puts newest first and unparsable last', () => {
        expect(sortTagsDesc(['26.3.9-rc1', 'latest', '26.3.X-rc1', '26.3.0-rc1', '26.4.0-rc1'])).toEqual([
            '26.4.0-rc1',
            '26.3.X-rc1',
            '26.3.9-rc1',
            '26.3.0-rc1',
            'latest',
        ]);
    });
    it('compareTags does not throw on unparsable and sorts them after parsable', () => {
        expect(compareTags('latest', '1.0.0-rc1')).toBeGreaterThan(0);
        expect(compareTags('1.0.0-rc1', 'latest')).toBeLessThan(0);
        expect(compareTags('a', 'b')).toBe(0);
    });
    it('parseTag handles null/undefined', () => {
        expect(parseTag(null)).toEqual({ release: '', rc: '' });
        expect(parseTag(undefined)).toEqual({ release: '', rc: '' });
    });
    it('parseTag splits release and rc', () => {
        expect(parseTag('26.1.0-rc7')).toEqual({ release: '26.1.0', rc: '7' });
        expect(parseTag('v26.3.X-rc1')).toEqual({ release: '26.3.X', rc: '1' });
        expect(parseTag('latest')).toEqual({ release: 'latest', rc: '' });
    });
});

describe('initials', () => {
    it('builds two-letter initials', () => {
        expect(initials('ivanova')).toBe('IV');
        expect(initials('p.ananev')).toBe('PA');
        expect(initials('')).toBe('');
    });
});

describe('plural', () => {
    const f = ['шаг', 'шага', 'шагов'];
    it('picks russian plural forms', () => {
        expect([1, 2, 5, 11, 21, 22, 25].map((n) => plural(n, f))).toEqual([
            'шаг',
            'шага',
            'шагов',
            'шагов',
            'шаг',
            'шага',
            'шагов',
        ]);
    });
});
