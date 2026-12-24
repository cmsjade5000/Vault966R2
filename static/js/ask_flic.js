(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const form = $("ask"),
    query = $("query"),
    response = $("response"),
    words = $("words"),
    cards = $("cards"),
    live = $("live"),
    clear = $("clear"),
    retry = $("ending-retry");
  const motion =
    window.VaultReducedMotion || matchMedia("(prefers-reduced-motion: reduce)");
  const pools = {
    quiet: [
      ["whisper", 4],
      ["house", 4],
      ["cut", 1],
    ],
    plain: [
      ["float", 5],
      ["cut", 4],
      ["type", 2],
    ],
    match: [
      ["spotlight", 5],
      ["float", 3],
      ["cut", 2],
    ],
    playful: [
      ["aside", 4],
      ["double", 4],
      ["type", 3],
      ["slam", 1],
    ],
    clarify: [
      ["house", 6],
      ["whisper", 3],
      ["cut", 1],
    ],
    pivot: [
      ["scratch", 8],
      ["cut", 1],
    ],
  };
  let generation = 0,
    recent = [],
    finalLines = [];
  const timers = new Set(),
    animations = new Set();
  const stop = () => {
    generation++;
    for (const t of timers) clearTimeout(t);
    timers.clear();
    for (const a of animations) a.cancel();
    animations.clear();
  };
  const later = (fn, ms, g) => {
    const t = setTimeout(() => {
      timers.delete(t);
      if (g === generation) fn();
    }, ms);
    timers.add(t);
  };
  const animate = (el, frames, ms, g, delay = 0, easing = "ease-out") => {
    if (motion.matches || !el.animate || g !== generation) return;
    const a = el.animate(frames, {
      duration: ms,
      delay,
      easing,
      fill: "backwards",
    });
    animations.add(a);
    a.onfinish = a.oncancel = () => animations.delete(a);
  };
  function choose(intent, hasSecond) {
    let p = (pools[intent] || pools.plain).filter(
      ([k]) => hasSecond || !["aside", "double"].includes(k),
    );
    const fresh = p.filter(([k]) => !recent.includes(k));
    if (fresh.length) p = fresh;
    let r = Math.random() * p.reduce((n, [, w]) => n + w, 0),
      key = p.at(-1)[0];
    for (const [k, w] of p)
      if ((r -= w) < 0) {
        key = k;
        break;
      }
    recent = [key, ...recent].slice(0, 2);
    return key;
  }
  function spans(lines) {
    words.replaceChildren();
    return lines.map((line, i) => {
      const el = document.createElement("span");
      el.className = i ? "second" : "first";
      el.textContent = line;
      words.append(el);
      return el;
    });
  }
  function present(lines, effect, g) {
    finalLines = lines;
    const [first, second] = spans(lines);
    response.dataset.effect = motion.matches ? "cut" : effect;
    if (motion.matches || effect === "cut" || !first) return;
    const fade = [{ opacity: 0 }, { opacity: 1 }];
    const rise = [
      { opacity: 0, transform: "translateY(5px)" },
      { opacity: 1, transform: "translateY(0)" },
    ];
    if (effect === "type") {
      const full = lines[0],
        tokens = full.match(/\S+\s*/g) || [full];
      first.textContent = "";
      tokens.forEach((_, i) =>
        later(
          () => (first.textContent = tokens.slice(0, i + 1).join("")),
          i * Math.min(135, 820 / Math.max(tokens.length - 1, 1)),
          g,
        ),
      );
      if (second)
        animate(
          second,
          fade,
          220,
          g,
          Math.min(1100, (tokens.length - 1) * 135 + 180),
        );
    } else if (effect === "double" || effect === "aside") {
      animate(first, fade, 230, g);
      if (second) {
        if (effect === "aside") second.classList.add("aside");
        animate(
          second,
          [
            { opacity: 0, transform: "translateX(5px)" },
            { opacity: 1, transform: "translateX(0)" },
          ],
          220,
          g,
          380,
        );
      }
    } else if (effect === "slam") {
      animate(
        first,
        [
          { opacity: 0, transform: "translateY(-12px) scale(1.05)" },
          { opacity: 1, transform: "translateY(0) scale(1)" },
        ],
        190,
        g,
        0,
        "cubic-bezier(.15,.8,.32,1)",
      );
      if (second) animate(second, fade, 150, g, 190);
    } else if (effect === "scratch") {
      animate(
        first,
        [
          { opacity: 0, transform: "translateX(-6px)" },
          { opacity: 1, transform: "translateX(0)" },
        ],
        190,
        g,
      );
      if (second) animate(second, fade, 200, g, 230);
    } else {
      const frames = ["float", "spotlight"].includes(effect) ? rise : fade;
      animate(first, frames, effect === "whisper" ? 380 : 240, g);
      if (second)
        animate(second, frames, 220, g, effect === "spotlight" ? 240 : 160);
    }
  }
  const storageKey = "vault:flic:return";
  const submit = form.querySelector('[type="submit"]');
  let active = null,
    offeredQuery = null,
    handle = "";
  function remember(key) {
    handle = key;
    try {
      if (key) sessionStorage.setItem(storageKey, key);
      else sessionStorage.removeItem(storageKey);
    } catch {}
    history.replaceState(
      history.state,
      "",
      location.pathname + (key ? "#picks" : ""),
    );
  }
  function post(op, body, signal) {
    return fetch("/ui/discover/ask", {
      method: "POST",
      cache: "no-store",
      redirect: "error",
      credentials: "same-origin",
      signal,
      headers: {
        "Content-Type": "text/plain;charset=UTF-8",
        "X-Flic-Action": op,
      },
      body,
    });
  }
  function reset() {
    stop();
    active?.abort();
    active = null;
    submit.disabled = false;
    form.removeAttribute("aria-busy");
    finalLines = [];
    words.replaceChildren();
    cards.replaceChildren();
    live.textContent = "";
    offeredQuery = null;
    retry.hidden = response.hidden = true;
    clear.hidden = !query.value;
  }
  function forget() {
    if (handle) post("clear", handle).catch(() => {});
    remember("");
  }
  function draw(items) {
    for (const item of items.slice(0, 3)) {
      const link = document.createElement("a");
      link.className = "pick";
      link.href =
        "/ui/movies/" +
        item.id +
        "?return_to=" +
        encodeURIComponent("/ui/discover#picks");
      const cover = document.createElement("span");
      cover.className = "cover";
      cover.textContent = "Vault 966";
      if (item.poster) {
        const img = new Image();
        img.alt = "";
        img.onerror = () => (cover.textContent = "Vault 966");
        img.src = item.poster;
        cover.replaceChildren(img);
      }
      const copy = document.createElement("span");
      copy.className = "copy";
      const heading = document.createElement("strong"),
        why = document.createElement("small");
      heading.textContent =
        item.title + (item.year ? " (" + item.year + ")" : "");
      why.textContent = item.reason;
      copy.append(heading, why);
      link.append(cover, copy);
      cards.append(link);
    }
  }
  async function run(op, body) {
    reset();
    const g = generation,
      controller = new AbortController();
    active = controller;
    const timeout = setTimeout(() => controller.abort(), 8000);
    submit.disabled = true;
    form.setAttribute("aria-busy", "true");
    clear.hidden = false;
    if (op === "without-ending") {
      response.hidden = false;
      response.focus({ preventScroll: true });
    }
    later(
      () => {
        response.hidden = false;
        words.textContent = live.textContent = "Checking the Vault…";
      },
      180,
      g,
    );
    try {
      const res = await post(op, body, controller.signal);
      if (!res.ok) throw new Error();
      const data = await res.json();
      if (g !== generation) return;
      stop();
      remember(data.handle || "");
      response.hidden = false;
      live.textContent = data.reply.join(" ");
      present(
        data.reply,
        op === "restore" || data.offer || data.broadened
          ? "cut"
          : choose(data.intent, data.reply.length > 1),
        generation,
      );
      if (
        op === "search" &&
        data.offer === "without-ending" &&
        query.value === body
      ) {
        offeredQuery = body;
        retry.hidden = false;
      }
      draw(data.items);
    } catch {
      if (g !== generation) return;
      stop();
      remember("");
      response.hidden = false;
      const message =
        op === "restore"
          ? "I couldn’t bring those picks back. Try a new search."
          : "I couldn’t check the Vault. Please try again.";
      words.textContent = live.textContent = message;
    } finally {
      clearTimeout(timeout);
      if (active === controller) {
        active = null;
        submit.disabled = false;
        form.removeAttribute("aria-busy");
      }
    }
  }
  query.addEventListener("input", () => {
    if (active || !response.hidden) {
      reset();
      if (handle) remember("");
    }
    clear.hidden = !query.value;
  });
  retry.addEventListener("click", () => {
    if (active || retry.hidden || !offeredQuery || query.value !== offeredQuery)
      return;
    run("without-ending", query.value);
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (active) return;
    forget();
    if (!/[\p{L}\p{N}]/u.test(query.value)) {
      query.value = "";
      reset();
      query.focus();
      return;
    }
    run("search", query.value);
  });
  clear.addEventListener("click", () => {
    query.value = "";
    reset();
    forget();
    query.focus();
  });
  motion.addEventListener("change", () => {
    if (motion.matches && finalLines.length) {
      stop();
      spans(finalLines);
    }
  });
  document.addEventListener("vault:profile-features", () => location.reload());
  window.addEventListener("pagehide", () => {
    query.value = "";
    reset();
  });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) {
      location.reload();
      return;
    }
    if (location.hash === "#picks") {
      try {
        handle = sessionStorage.getItem(storageKey) || "";
      } catch {}
      if (handle) run("restore", handle);
    }
  });
})();
