const test = require("node:test"),
  assert = require("node:assert/strict"),
  fs = require("node:fs"),
  vm = require("node:vm");
const code = fs.readFileSync(
  __dirname + "/../../static/js/browser_motion.js",
  "utf8",
);
const K = "vault-display-performance-v1";
function model(options = {}) {
  const w = new EventTarget(),
    doc = new EventTarget(),
    system = new EventTarget(),
    control = new EventTarget();
  const root = { dataset: {}, toggleAttribute: () => {} },
    hint = {},
    row = {},
    storage = { ...options.storage },
    map = new Map();
  const radios = { auto: {}, light: {}, full: {} };
  let id = 0,
    now = 0,
    count = 0;
  Object.assign(doc, {
    createDocumentFragment: () => new EventTarget(),
    documentElement: root,
    hidden: false,
    getElementById: (s) => (s === "display-performance" ? control : hint),
  });
  Object.assign(control, {
    closest: () => row,
    querySelector: (s) => radios[s.split('"')[1]],
  });
  const timeout = (fn, delay) => {
    map.set(++id, [now + delay, fn]);
    return id;
  };
  const advance = (ms) => {
    let end = now + ms;
    for (let i = 0; i < 200; i++) {
      const tasks = [...map.entries()]
        .filter(([, a]) => a[0] <= end)
        .sort((a, b) => a[1][0] - b[1][0]);
      if (!tasks.length) break;
      const [i, [t, fn]] = tasks[0];
      map.delete(i);
      now = t;
      fn(t);
    }
    now = end;
  };
  const raf = options.noRAF
    ? undefined
    : (fn) => {
        count++;
        return timeout(fn, options.stall ? 2200 : options.frame || 16);
      };
  Object.assign(system, { matches: !!options.os });
  Object.assign(w, {
    devicePixelRatio: options.dpr || 1,
    CSS: { supports: () => !options.noCss },
    matchMedia: options.noMedia ? undefined : () => system,
    requestAnimationFrame: raf,
    cancelAnimationFrame: (i) => map.delete(i),
  });
  const localStorage = {
    getItem: (k) => {
      if (options.readError) throw Error();
      return storage[k] ?? null;
    },
    setItem: (k, v) => {
      if (options.writeError) throw Error();
      storage[k] = v;
    },
  };
  const context = {
    window: w,
    document: doc,
    EventTarget: undefined,
    Event,
    requestAnimationFrame: raf,
    localStorage,
    navigator: { hardwareConcurrency: options.cpu, deviceMemory: options.ram },
    innerWidth: options.width || 1024,
    innerHeight: 768,
    devicePixelRatio: options.dpr || 1,
    setTimeout: timeout,
    clearTimeout: (i) => map.delete(i),
  };
  vm.runInNewContext(code, context);
  doc.dispatchEvent(new Event("DOMContentLoaded"));
  return {
    advance,
    effect: () => root.dataset.displayEffects,
    count: () => count,
    control,
    hint,
    radios,
    storage,
    doc,
    w,
    system,
    choose: (v) => {
      control.value = v;
      control.dispatchEvent(new Event("change"));
    },
  };
}
for (const [name, opt, expect, frames] of [
  ["Safari-style missing hardware hints with good cadence", {}, "full", 17],
  ["low core count", { cpu: 2 }, "light", 0],
  ["low RAM", { ram: 2 }, "light", 0],
  ["high pixel budget", { dpr: 4 }, "light", 0],
  ["slow frames", { frame: 40 }, "light", 17],
  ["stalled frames bounded by deadline", { stall: true }, "light", 1],
  ["unsupported CSS", { noCss: true }, "light", 0],
  ["no RAF", { noRAF: true }, "light", 0],
  ["no OS preference capability", { noMedia: true }, "light", 0],
  ["storage denied", { readError: true }, "light", 0],
  ["unknown saved mode", { storage: { [K]: "?x" } }, "light", 0],
  [
    "saved legacy still",
    { storage: { "vault-library-lighting-v1": "still" } },
    "light",
    0,
  ],
  [
    "legacy reduced motion",
    { storage: { "vault-reduce-motion-v1": "1" } },
    "light",
    0,
  ],
  [
    "explicit full with OS Reduce Motion",
    { os: true, storage: { [K]: "full" } },
    "light",
    0,
  ],
  [
    "explicit Full unsupported",
    { noCss: true, storage: { [K]: "full" } },
    "light",
    0,
  ],
  [
    "user Full wins over conservative CPU hint",
    { cpu: 2, storage: { [K]: "full" } },
    "full",
    0,
  ],
])
  test(name, () => {
    const m = model(opt);
    if (!opt.storage?.[K]) assert.equal(m.effect(), "light");
    m.advance(6000);
    assert.equal(m.effect(), expect);
    assert.equal(m.count(), frames);
    m.advance(5000);
    assert.equal(m.count(), frames);
  });
test("write failure fails still and explains limitation", () => {
  const m = model({ writeError: true });
  m.advance(1000);
  m.choose("full");
  assert.equal(m.effect(), "light");
  assert(m.control.disabled);
  assert.match(m.hint.textContent, /can’t save/);
});
test("backgrounded sample canceled and retries after visibility", () => {
  const m = model();
  m.advance(350);
  m.doc.hidden = true;
  m.doc.dispatchEvent(new Event("visibilitychange"));
  const c = m.count();
  m.advance(6000);
  assert.equal(m.count(), c);
  assert.equal(m.effect(), "light");
  m.doc.hidden = false;
  m.doc.dispatchEvent(new Event("visibilitychange"));
  m.advance(1000);
  assert.equal(m.effect(), "full");
});

test("preference persists locally; separate browser storage stays independent", () => {
  const a = model(),
    b = model();
  a.choose("light");
  b.advance(1600);
  assert.equal(a.effect(), "light");
  assert.equal(b.effect(), "full");
  assert.equal(a.storage[K], "light");
  assert.equal(b.storage[K], undefined);
  assert.equal(model({ storage: a.storage }).radios.light.checked, true);
});
test("storage synchronization and OS changes emit the effective preference", () => {
  const a = model();
  a.advance(1500);
  let changes = 0;
  a.w.VaultReducedMotion.addEventListener("change", () => changes++);
  a.storage[K] = "light";
  let e = new Event("storage");
  Object.defineProperty(e, "key", { value: K });
  a.w.dispatchEvent(e);
  assert.equal(a.effect(), "light");
  assert.equal(changes, 1);
  a.choose("full");
  assert.equal(a.effect(), "full");
  a.system.matches = true;
  a.system.dispatchEvent(new Event("change"));
  assert.equal(a.effect(), "light");
  assert.equal(changes, 3);
});
