import { expect, it } from 'vitest';
import { init } from '../js/rules.js';

it('renders rules, default and QA statuses', async () => {
    mockApi.get_rules.mockResolvedValue({
        rules: [
            { type: 'Bug', status: 'DEV Ready For Testing' },
            { type: 'Sub-task', status: 'Closed' },
        ],
        default: 'Testing',
        qa_statuses: ['Testing', 'DEV Ready For Testing'],
    });
    await init();
    const rows = [...document.querySelectorAll('#rules-body tr')].map((r) => r.textContent);
    expect(rows).toEqual(['BugDEV Ready For Testing', 'Sub-taskClosed', 'остальные типыTesting']);
    expect(document.getElementById('rules-qa').textContent).toBe('Исполнитель меняется для статусов: Testing, DEV Ready For Testing');
});
