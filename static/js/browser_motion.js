// Loaded before the stylesheets so the first frame respects this browser.
(() => {
  const key = "vault-reduce-motion-v1";
  const system = window.matchMedia?.("(prefers-reduced-motion: reduce)");
  const motion = new EventTarget();
  window.VaultReducedMotion = motion;
  let optedIn = false;
  let unavailable = false;
  let control;
  let hint;

  const sync = () => {
    const reduced = optedIn || Boolean(system?.matches);
    document.documentElement.toggleAttribute("data-reduce-motion", reduced);
    if (control) {
      control.checked = optedIn;
      control.disabled = unavailable;
      hint.textContent = unavailable
        ? "Browser storage is unavailable. Vault can’t save this setting."
        : system?.matches
          ? "Your device already reduces motion. Turning this off won’t override it."
          : "Keep filters and other effects still for everyone using this browser.";
    }
    if (motion.matches !== reduced) {
      motion.matches = reduced;
      motion.dispatchEvent(new Event("change"));
    }
  };

  const read = () => {
    try {
      optedIn = localStorage.getItem(key) === "1";
      unavailable = false;
    } catch {
      unavailable = true;
    }
    sync();
  };

  read();
  if (system?.addEventListener) system.addEventListener("change", sync);
  else system?.addListener(sync);
  window.addEventListener("storage", (event) => {
    if (event.key === key || event.key === null) read();
  });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) read();
  });

  document.addEventListener("DOMContentLoaded", () => {
    control = document.getElementById("browser-motion");
    if (!control) return;
    hint = document.getElementById("browser-motion-hint");
    control.addEventListener("change", () => {
      try {
        if (control.checked) localStorage.setItem(key, "1");
        else localStorage.removeItem(key);
        optedIn = control.checked;
      } catch {
        unavailable = true;
      }
      sync();
    });
    sync();
    control.closest("[data-browser-motion-setting]").hidden = false;
  });
})();
