// Единственная точка обращения к мосту pywebview (в тестах — глобальный мок).
export const api = new Proxy(
    {},
    {
        get:
            (_target, name) =>
            (...args) =>
                globalThis.pywebview.api[name](...args),
    },
);
