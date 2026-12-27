const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(
  path.join(__dirname, "../../static/js/library_search_examples.js"),
  "utf8",
);

function mount(examples, { reduce = false, intro = false } = {}) {
  const motion = Object.assign(new EventTarget(), { matches: reduce });
  const label = { textContent: "" };
  const hint = {
    dataset: { examples: JSON.stringify(examples) },
    querySelector: () => label,
    isConnected: true,
    classList: { add() {}, remove() {} },
  };
  const input = Object.assign(new EventTarget(), {
    value: "",
    parentElement: { dataset: {} },
  });
  const document = Object.assign(new EventTarget(), {
    visibilityState: "visible",
    body: { dataset: {} },
  });
  const timers = new Map();
  let frame;
  const window = Object.assign(new EventTarget(), {
    VaultReducedMotion: motion,
    sessionStorage: { getItem: () => (intro ? null : "1"), setItem() {} },
    requestAnimationFrame(fn) {
      frame = fn;
      return 1;
    },
    cancelAnimationFrame() {
      frame = null;
    },
    setTimeout(fn, delay) {
      timers.set(delay, () => {
        timers.delete(delay);
        fn();
      });
      return delay;
    },
    clearTimeout(delay) {
      timers.delete(delay);
    },
  });
  vm.runInNewContext(source, { window, document, AbortController });
  const stop = window.VaultSearchExamples.init({
    querySelector: (s) => (s === "#search-q" ? input : hint),
  });
  return { stop, document, label, motion, timers, input, frame: () => frame };
}

test("no legacy list, network or persisted shuffle", () => {
  assert.doesNotMatch(
    source,
    /Titanic|GROUPS|localStorage|fetch\(|search-hint-shuffle/,
  );
  for (const data of [[], null, undefined, [""], [1]]) {
    const view = mount(data);
    assert.equal(view.label.textContent, "");
    assert.equal(view.timers.size, 0);
  }
});

test("two live terms repeat only after a full turn at the original cadence", () => {
  const v = mount(["A", "B"]);
  for (const expected of ["A", "B", "A"]) {
    assert.equal(v.label.textContent, expected);
    v.timers.get(5340)();
    v.timers.get(260)();
  }
});

test("singleton and reduced motion stay still", () => {
  for (const v of [
    mount(["Solo"]),
    mount(["Solo", "Other"], { reduce: true }),
  ]) {
    assert.equal(v.label.textContent, "Solo");
    assert.equal(v.timers.size, 0);
  }
});

test("stale callbacks cannot revive the intro or a fading term", () => {
  for (const intro of [true, false]) {
    const v = mount(["Example", "Other"], { intro });
    if (!intro) v.timers.get(5340)();
    const late = intro ? v.frame() : v.timers.get(260);
    v.stop();
    late(125);
    assert.equal(v.label.textContent, "");
    assert.equal(v.timers.size, 0);
  }
});

test("input, focus, motion switches and hidden features", () => {
  const v = mount(["Sample", "Other"]);
  v.document.activeElement = v.input;
  v.input.dispatchEvent(new Event("focus"));
  assert.equal(v.label.textContent, "");
  v.input.value = "my words";
  v.document.activeElement = null;
  v.input.dispatchEvent(new Event("blur"));
  assert.equal(v.input.value, "my words");
  assert.equal(v.label.textContent, "");
  v.input.value = "";
  v.input.dispatchEvent(new Event("input"));
  v.motion.matches = true;
  v.motion.dispatchEvent(new Event("change"));
  assert.equal(v.label.textContent, "Other");
  assert.equal(v.timers.size, 0);
  v.document.body.dataset.vaultHiddenFeatures = "search_hints";
  v.document.dispatchEvent(new Event("vault:profile-features"));
  assert.equal(v.label.textContent, "");
});
