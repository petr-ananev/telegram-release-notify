import { describe, expect, it } from 'vitest';
import { api } from '../js/api.js';

describe('api proxy', () => {
    it('forwards calls with args to the bridge', async () => {
        mockApi.get_rules.mockResolvedValue({ rules: [1] });
        await api.get_rules('a', 2);
        expect(mockApi.get_rules).toHaveBeenCalledWith('a', 2);
    });
    it('resolves with the bridge value', async () => {
        mockApi.test_jira.mockResolvedValue({ ok: true });
        expect(await api.test_jira()).toEqual({ ok: true });
    });
    it('is not thenable', () => {
        expect(api.then).toBeUndefined();
    });
    it('rejects instead of throwing when bridge is missing', async () => {
        const saved = globalThis.pywebview;
        globalThis.pywebview = undefined;
        try {
            await expect(api.get_rules()).rejects.toThrow();
        } finally {
            globalThis.pywebview = saved;
        }
    });
});
