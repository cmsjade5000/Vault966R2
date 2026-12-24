// Runs before CSS. No device identification, network calls, or account writes.
// VaultReducedMotion is shared by the Library, login, Flic and detail controllers.
(() => {
  const key = "vault-display-performance-v1";
  const oldMotion = "vault-reduce-motion-v1";
  const oldLighting = "vault-library-lighting-v1";
  const modes = ["auto", "full", "light"];
  const system = window.matchMedia?.("(prefers-reduced-motion: reduce)");
  // Detached DOM nodes are event targets even on engines where EventTarget
  // itself is missing or cannot be constructed.
  const motion = document.createDocumentFragment();
  window.VaultReducedMotion = motion;
  const root = document.documentElement;
  let mode = "auto",
    blocked = false,
    score = null;
  let control,
    hint,
    frame = 0,
    timer = 0,
    deadline = 0,
    probing = false;
  const capable = () =>
    !!(
      system &&
      window.CSS?.supports?.("container-type", "inline-size") &&
      window.requestAnimationFrame &&
      window.cancelAnimationFrame
    );
  // Safari often omits memory information. Missing optional hints neither pass
  // nor fail a browser; actual frame pacing is still required for Automatic.
  const eligible = () =>
    capable() &&
    !(navigator.hardwareConcurrency > 0 && navigator.hardwareConcurrency < 4) &&
    !(navigator.deviceMemory > 0 && navigator.deviceMemory < 4) &&
    innerWidth * innerHeight * (window.devicePixelRatio || 1) ** 2 < 7000000;

  const cancel = () => {
    clearTimeout(timer);
    clearTimeout(deadline);
    if (frame) window.cancelAnimationFrame(frame);
    frame = timer = deadline = 0;
    probing = false;
  };
  function sync() {
    const autoOK = mode === "auto" && eligible();
    const reduced =
      blocked ||
      !system ||
      system.matches ||
      mode === "light" ||
      !capable() ||
      (mode === "auto" && (!autoOK || score !== true));
    root.toggleAttribute("data-reduce-motion", reduced);
    root.dataset.displayEffects = reduced ? "light" : "full";
    if (control) {
      control.querySelector('input[value="' + mode + '"]').checked = true;
      control.disabled = blocked;
      hint.textContent = blocked
        ? "Lightweight is active. This browser can’t save display settings."
        : system?.matches
          ? "Lightweight is active because your device requests reduced motion."
          : !capable()
            ? "Lightweight is active. Some effects aren’t supported in this browser."
            : mode === "auto" && autoOK && score === null
              ? "Checking this browser’s display performance…"
              : (reduced ? "Lightweight" : "Full Effects") +
                " is active on this browser only.";
    }
    if (motion.matches !== reduced) {
      motion.matches = reduced;
      motion.dispatchEvent(new Event("change"));
    }
    if (!autoOK || system.matches || blocked || document.hidden) {
      cancel();
      return;
    }
    if (score !== null || probing) return;
    probing = true;
    timer = setTimeout(() => {
      // At most 17 visible frames and one second; never benchmark continuously.
      let previous,
        deltas = [];
      const finish = (result) => {
        cancel();
        score = result;
        sync();
      };
      deadline = setTimeout(() => finish(false), 1000);
      const tick = (now) => {
        if (document.hidden) {
          cancel();
          return;
        }
        if (previous !== undefined) deltas.push(now - previous);
        previous = now;
        if (deltas.length < 16) {
          frame = requestAnimationFrame(tick);
          return;
        }
        deltas.sort((a, b) => a - b);
        finish(deltas[0] > 0 && deltas[8] < 25 && deltas[13] < 37);
      };
      frame = requestAnimationFrame(tick);
    }, 300);
  }
  function read() {
    try {
      const saved = localStorage.getItem(key);
      if (modes.includes(saved)) mode = saved;
      else if (
        saved !== null ||
        localStorage.getItem(oldMotion) === "1" ||
        localStorage.getItem(oldLighting) === "still"
      )
        mode = "light";
      else mode = "auto";
    } catch {
      blocked = true;
      mode = "light";
    }
    sync();
  }
  read();
  if (system?.addEventListener) system.addEventListener("change", sync);
  else system?.addListener?.(sync);
  document.addEventListener("visibilitychange", sync);
  window.addEventListener("resize", sync, { passive: true });
  window.addEventListener("storage", (e) => {
    if ([key, oldMotion, oldLighting, null].includes(e.key)) read();
  });
  window.addEventListener("pageshow", (e) => {
    if (e.persisted) read();
  });
  document.addEventListener("DOMContentLoaded", () => {
    control = document.getElementById("display-performance");
    if (!control) return;
    hint = document.getElementById("display-performance-hint");
    control.addEventListener("change", (event) => {
      const next = event.target.value;
      if (!modes.includes(next)) return;
      try {
        localStorage.setItem(key, next);
        mode = next;
      } catch {
        blocked = true;
        mode = "light";
      }
      sync();
    });
    sync();
    control.closest("[data-browser-motion-setting]").hidden = false;
  });
})();
