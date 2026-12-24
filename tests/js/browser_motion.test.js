const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");
const script = fs.readFileSync(
  path.resolve(__dirname, "../../static/js/browser_motion.js"),
  "utf8",
);

const load = ({
  storage = new Map(),
  systemReduced = false,
  blocked = false,
} = {}) => {
  const system = new EventTarget();
  system.matches = systemReduced;
  const window = new EventTarget();
  window.matchMedia = () => system;
  const document = new EventTarget();
  const row = { hidden: true };
  const control = new EventTarget();
  control.closest = () => row;
  const hint = {};
  const html = {};
  document.documentElement = {
    toggleAttribute: (key, value) => (html[key] = value),
  };
  document.getElementById = (id) => (id === "browser-motion" ? control : hint);
  const localStorage = {
    getItem: (key) => {
      if (blocked) throw Error("blocked");
      return storage.get(key);
    },
    setItem: (key, value) => {
      if (blocked) throw Error("blocked");
      storage.set(key, value);
    },
    removeItem: (key) => storage.delete(key),
  };
  vm.runInNewContext(script, {
    window,
    document,
    localStorage,
    Event,
    EventTarget,
  });
  document.dispatchEvent(new Event("DOMContentLoaded"));
  return { window, system, control, hint, row, html, storage };
};
const key = "vault-reduce-motion-v1";

test("preference persists locally and does not affect separate browsers", () => {
  const first = load(),
    second = load();
  assert.equal(first.row.hidden, false);
  assert.equal(first.html["data-reduce-motion"], false);
  first.control.checked = true;
  first.control.dispatchEvent(new Event("change"));
  assert.equal(first.storage.get(key), "1");
  assert.equal(first.window.VaultReducedMotion.matches, true);
  assert.equal(second.window.VaultReducedMotion.matches, false);
  assert.equal(load({ storage: first.storage }).control.checked, true);
  first.control.checked = false;
  first.control.dispatchEvent(new Event("change"));
  assert.equal(first.storage.has(key), false);
});

test("system preference, storage events and blocked storage remain safe", () => {
  const h = load({ systemReduced: true });
  assert.equal(h.control.checked, false);
  assert.equal(h.html["data-reduce-motion"], true);
  h.system.matches = false;
  h.system.dispatchEvent(new Event("change"));
  assert.equal(h.html["data-reduce-motion"], false);
  h.storage.set(key, "1");
  const e = new Event("storage");
  Object.defineProperty(e, "key", { value: key });
  h.window.dispatchEvent(e);
  assert.equal(h.control.checked, true);
  assert.equal(h.window.VaultReducedMotion.matches, true);
  const failed = load({ blocked: true, systemReduced: true });
  assert.equal(failed.control.disabled, true);
  assert.equal(failed.window.VaultReducedMotion.matches, true);
  assert.match(failed.hint.textContent, /storage is unavailable/);
});
