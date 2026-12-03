// Единственная точка обращения к мосту pywebview (в тестах — глобальный мок).
export const api = new Proxy(
    {},
    {
        get: (_target, name) =>
            typeof name !== 'string' || name === 'then'
                ? undefined
                : async (...args) => globalThis.pywebview.api[name](...args),
    },
);
