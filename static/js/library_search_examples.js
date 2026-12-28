(function () {
  const INTRO_KEY = "vault966:search-hint-intro:v1";
  const HOLD_MS = 5000;
  const FADE_MS = 260;
  const REVEAL_MS = 340;
  let introUsed = false;

  function claimIntro() {
    if (introUsed) return false;
    introUsed = true;
    try {
      if (window.sessionStorage.getItem(INTRO_KEY) === "1") return false;
      window.sessionStorage.setItem(INTRO_KEY, "1");
    } catch {
      // The intro still runs at most once per page when storage is blocked.
    }
    return true;
  }

  function hintGraphemes(text) {
    if (typeof Intl.Segmenter === "function") {
      return Array.from(
        new Intl.Segmenter(undefined, { granularity: "grapheme" }).segment(
          text,
        ),
        ({ segment }) => segment,
      );
    }
    // Older WebKit can still type ASCII. Reveal any other sample at once
    // rather than splitting an accented character or an emoji cluster.
    return /^[\x20-\x7E]+$/.test(text) ? Array.from(text) : [text];
  }

  function init(shell) {
    const input = shell.querySelector("#search-q");
    const hint = shell.querySelector("[data-library-search-hint]");
    const label = hint?.querySelector("[data-library-search-hint-text]");
    if (!input || !hint || !label) return;
    // The server shuffled this sample for this results shell only.
    let examples;
    try {
      examples = JSON.parse(hint.dataset.examples);
    } catch {
      return;
    }
    if (
      !Array.isArray(examples) ||
      !examples.length ||
      !examples.every((text) => typeof text === "string" && text.trim())
    )
      return;
    let index = 0;
    const draw = () => examples[index++ % examples.length];
    const field = input.parentElement;
    const motion =
      window.VaultReducedMotion ||
      window.matchMedia("(prefers-reduced-motion: reduce)");
    const listeners = new AbortController();
    const { signal } = listeners;
    let timer;
    let frame;
    let activeText = "";
    let staticText = "";
    let inView = !("IntersectionObserver" in window);
    let observer;

    const eligible = () =>
      !signal.aborted &&
      inView &&
      hint.isConnected &&
      !document.body?.dataset.vaultHiddenFeatures
        ?.split(" ")
        .includes("search_hints") &&
      document.visibilityState === "visible" &&
      document.activeElement !== input &&
      input.value === "";

    function clear() {
      window.clearTimeout(timer);
      window.cancelAnimationFrame(frame);
      timer = undefined;
      frame = undefined;
      activeText = "";
      delete field.dataset.searchHintActive;
      hint.classList.remove("is-leaving", "is-revealing");
      label.textContent = "";
    }

    function hold(transition = 0) {
      if (examples.length === 1) return;
      timer = window.setTimeout(() => {
        if (!eligible() || motion.matches) {
          sync();
          return;
        }
        hint.classList.remove("is-revealing");
        hint.classList.add("is-leaving");
        timer = window.setTimeout(() => {
          timer = undefined;
          show();
        }, FADE_MS);
      }, HOLD_MS + transition);
    }

    function present(text, animate) {
      const intro = claimIntro();
      activeText = text;
      field.dataset.searchHintActive = "";
      hint.classList.remove("is-leaving", "is-revealing");

      if (motion.matches) {
        label.textContent = text;
        return;
      }

      const graphemes = intro && animate ? hintGraphemes(text) : null;
      if (graphemes && graphemes.length > 1) {
        const duration = Math.max(800, Math.min(1500, graphemes.length * 68));
        let start;
        let length = 1;
        label.textContent = graphemes[0];
        const type = (now) => {
          if (!eligible() || motion.matches) {
            sync();
            return;
          }
          if (start === undefined) start = now;
          const progress = Math.min(1, (now - start) / duration);
          const next = 1 + Math.floor(progress * (graphemes.length - 1));
          if (next !== length) {
            length = next;
            label.textContent = graphemes.slice(0, next).join("");
          }
          if (progress < 1) {
            frame = window.requestAnimationFrame(type);
          } else {
            frame = undefined;
            hold();
          }
        };
        frame = window.requestAnimationFrame(type);
      } else {
        label.textContent = text;
        if (animate) hint.classList.add("is-revealing");
        hold(animate ? REVEAL_MS : 0);
      }
    }

    function show() {
      if (!eligible()) {
        clear();
        return;
      }
      if (motion.matches && !staticText) staticText = draw();
      present(motion.matches ? staticText : draw(), true);
    }

    function sync() {
      if (!eligible()) clear();
      else if (!activeText) show();
    }

    function syncMotion() {
      const text = activeText;
      clear();
      staticText = motion.matches ? text : "";
      if (text && eligible()) present(text, false);
      else sync();
    }

    for (const event of ["focus", "blur", "input", "search"]) {
      input.addEventListener(event, sync, { signal });
    }
    document.addEventListener("visibilitychange", sync, { signal });
    document.addEventListener("vault:profile-features", sync, { signal });
    window.addEventListener("pagehide", clear, { signal });
    window.addEventListener("pageshow", sync, { signal });
    motion.addEventListener("change", syncMotion, { signal });
    if ("IntersectionObserver" in window) {
      observer = new IntersectionObserver(
        ([entry]) => {
          inView = entry.isIntersecting && entry.intersectionRatio >= 0.5;
          sync();
        },
        { threshold: [0, 0.5] },
      );
      observer.observe(input);
    }
    sync();
    return () => {
      listeners.abort();
      delete hint.dataset.examples;
      observer?.disconnect();
      clear();
    };
  }

  window.VaultSearchExamples = { init };
})();
