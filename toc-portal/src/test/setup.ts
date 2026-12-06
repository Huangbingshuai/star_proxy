import "@testing-library/jest-dom/vitest";

function createMemoryStorage(): Storage {
  const values = new Map<string, string>();
  return {
    get length() { return values.size; },
    clear() { values.clear(); },
    getItem(key) { return values.get(String(key)) ?? null; },
    key(index) { return [...values.keys()][index] ?? null; },
    removeItem(key) { values.delete(String(key)); },
    setItem(key, value) { values.set(String(key), String(value)); },
  };
}

// Vitest's jsdom globals can expose Node's unavailable storage value instead of JSDOM storage.
Object.defineProperty(window, "localStorage", { configurable: true, value: createMemoryStorage() });
Object.defineProperty(window, "sessionStorage", { configurable: true, value: createMemoryStorage() });
if (!window.matchMedia) {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    value: (media: string): MediaQueryList => ({
      matches: false,
      media,
      onchange: null,
      addListener() {},
      removeListener() {},
      addEventListener() {},
      removeEventListener() {},
      dispatchEvent() { return false; },
    }),
  });
}
if (!document.elementFromPoint) {
  Object.defineProperty(document, "elementFromPoint", { configurable: true, value: () => null });
}
