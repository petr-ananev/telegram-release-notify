import { afterEach, beforeEach, vi } from 'vitest';
import rawHtml from './app/web/index.html?raw';
import { reset as resetState } from './app/web/js/state.js';

const API_METHODS = [
    'get_settings',
    'save_settings',
    'set_ui_prefs',
    'set_window_theme',
    'get_rules',
    'test_telegram',
    'test_jira',
    'test_gitlab',
    'get_gitlab_tags',
    'parse_and_fetch',
    'fetch_from_gitlab',
    'execute',
    'retry_ticket',
    'resend_telegram',
    'save_rules',
    'preview_rules',
    'refresh_jira_fields',
    'export_rules',
    'import_rules',
    'check_update',
    'install_update',
];

const mockApi = Object.fromEntries(API_METHODS.map((m) => [m, vi.fn()]));
globalThis.mockApi = mockApi;
globalThis.pywebview = { api: mockApi };

globalThis.DEFAULT_SETTINGS = {
    bot_token: '',
    chat_id: '',
    telegram_proxy: '',
    jira_host: '',
    jira_username: '',
    jira_password: '',
    gitlab_host: '',
    gitlab_token: '',
    gitlab_project: '',
    qa_testers: [],
    qa_lead: '',
    theme: 'system',
    last_input_mode: 'manual',
    ticket_columns: {},
    valid: true,
    gitlab_ready: false,
    app_version: 'v1.0.0',
};

// jsdom не реализует matchMedia — управляемая заглушка.
const media = { dark: false, listeners: new Set() };
globalThis.__media = media;
globalThis.matchMedia = window.matchMedia = (query) => ({
    media: query,
    get matches() {
        return media.dark;
    },
    addEventListener: (_type, cb) => media.listeners.add(cb),
    removeEventListener: (_type, cb) => media.listeners.delete(cb),
});
globalThis.fireMediaChange = () => media.listeners.forEach((cb) => cb({ matches: media.dark }));

function resetApi() {
    for (const m of API_METHODS) mockApi[m].mockReset();
    mockApi.get_settings.mockResolvedValue({ ...globalThis.DEFAULT_SETTINGS });
    const emptyRules = { version: 1, rules: [], default: 'Testing', qa_statuses: [] };
    mockApi.get_rules.mockResolvedValue({
        ruleset: emptyRules,
        defaults: emptyRules,
        statuses: ['Testing'],
        catalog: [],
        fields_fetched_at: null,
        has_search: false,
    });
    mockApi.get_gitlab_tags.mockResolvedValue({ tags: [] });
    for (const m of API_METHODS.filter((x) => !['get_settings', 'get_rules', 'get_gitlab_tags'].includes(x))) {
        mockApi[m].mockResolvedValue({});
    }
}

beforeEach(() => {
    document.body.innerHTML = rawHtml;
    document.documentElement.className = 'booting';
    delete document.documentElement.dataset.theme;
    media.dark = false;
    media.listeners.clear();
    resetState();
    resetApi();
});

afterEach(() => {
    document.body.innerHTML = '';
});
