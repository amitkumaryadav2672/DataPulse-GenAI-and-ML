import "@testing-library/jest-dom";
import { afterEach, vi } from "vitest";
import { cleanup, configure } from "@testing-library/react";

configure({ asyncUtilTimeout: 5000 });

// Node 26 exposes an experimental global localStorage without --localstorage-file;
// provide a standard in-memory Storage implementation for jsdom tests.
const storageData = new Map();
const memoryStorage = {
  getItem: (key) => (storageData.has(key) ? storageData.get(key) : null),
  setItem: (key, value) => {
    storageData.set(String(key), String(value));
  },
  removeItem: (key) => {
    storageData.delete(String(key));
  },
  clear: () => {
    storageData.clear();
  },
  key: (index) => Array.from(storageData.keys())[index] ?? null,
  get length() {
    return storageData.size;
  },
};

Object.defineProperty(globalThis, "localStorage", {
  value: memoryStorage,
  configurable: true,
});
if (typeof window !== "undefined") {
  Object.defineProperty(window, "localStorage", {
    value: memoryStorage,
    configurable: true,
  });
}

if (typeof globalThis.ResizeObserver === "undefined") {
  globalThis.ResizeObserver = class ResizeObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
}

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.restoreAllMocks();
});
