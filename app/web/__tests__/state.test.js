import { describe, expect, it } from 'vitest';
import { defaultTarget, effectiveTarget, isManual, manualOverrides, setOverride, state } from '../js/state.js';

const ticket = (over = {}) => ({ key: 'T-1', target: 'Testing', skipReason: null, selected: true, override: undefined, ...over });

describe('state helpers', () => {
    it('defaultTarget is null for auto-skip, but keeps the target when already there', () => {
        expect(defaultTarget(ticket())).toBe('Testing');
        expect(defaultTarget(ticket({ skipReason: 'already' }))).toBe('Testing');
        expect(defaultTarget(ticket({ skipReason: 'no_path' }))).toBeNull();
        expect(defaultTarget(ticket({ target: null, skipReason: 'rule_keep' }))).toBeNull();
    });
    it('effectiveTarget prefers override, including null', () => {
        expect(effectiveTarget(ticket({ override: 'Review' }))).toBe('Review');
        expect(effectiveTarget(ticket({ override: null }))).toBeNull();
    });
    it('setOverride equal to default clears manual flag', () => {
        const t = ticket();
        setOverride(t, 'Review');
        expect(isManual(t)).toBe(true);
        setOverride(t, 'Testing');
        expect(isManual(t)).toBe(false);
        const s = ticket({ skipReason: 'no_path' });
        setOverride(s, null);
        expect(isManual(s)).toBe(false);
    });
    it('manualOverrides includes only selected manual tickets', () => {
        state.tickets = [
            ticket({ key: 'A', override: 'Review' }),
            ticket({ key: 'B', override: null }),
            ticket({ key: 'C' }),
            ticket({ key: 'D', override: 'Review', selected: false }),
        ];
        expect(manualOverrides()).toEqual({ A: 'Review', B: null });
    });
});
