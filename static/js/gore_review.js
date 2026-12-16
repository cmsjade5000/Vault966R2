(() => {
  const root = document.querySelector("[data-deck]");
  if (!root) return;
  const $ = (id) => document.getElementById(id);
  const { pending, history } = JSON.parse(root.dataset.deck);
  const choices = [...root.querySelectorAll("[data-choice]")];
  const key = "vault-gore-skips:" + root.dataset.actor;
  const label = (v) => (v ? v[0].toUpperCase() + v.slice(1) : "Unknown");
  const text = (id, value) => {
    $(id).textContent = value;
  };
  const visible = (id, show) => {
    $(id).hidden = !show;
  };
  const remember = () => {
    try {
      sessionStorage.setItem(key, JSON.stringify([...skips]));
    } catch {
      /* In-memory pass still works in private browsing. */
    }
  };
  const skips = new Set();
  try {
    for (const id of JSON.parse(sessionStorage.getItem(key) || "[]")) {
      if (pending.includes(id)) skips.add(id);
    }
  } catch {
    /* Ignore unavailable session storage. */
  }
  let queue = pending.filter((id) => !skips.has(id));
  let total = pending.length;
  let card = null,
    loading = false,
    editing = false,
    target = null;
  let readyAt = 0;
  const busy = (value) => {
    loading = value;
    $("skips").disabled = value || !skips.size;
    $("card").setAttribute("aria-busy", String(value));
    for (const b of [
      ...choices,
      $("skip"),
      $("clear"),
      $("back"),
      $("history-open"),
    ]) {
      b.disabled = value;
    }
  };
  function progress() {
    const seen = total - queue.length;
    text("count", seen + " of " + total + " complete this pass");
    text(
      "skips",
      skips.size ? "Revisit skips (" + skips.size + ")" : "0 skipped",
    );
    $("skips").disabled = loading || !skips.size;
    $("progress").max = total || 1;
    $("progress").value = total ? seen : 1;
  }
  function fail(message) {
    busy(false);
    card = null;
    for (const b of [...choices, $("skip"), $("clear")]) b.disabled = true;
    text("notice", "");
    $("problem").querySelector("span").textContent = message;
    text("leave", editing ? "Back to deck" : "Set aside");
    visible("problem", true);
    $("retry").focus();
  }
  function render(data) {
    card = data;
    const img = $("art");
    img.hidden = true;
    img.removeAttribute("src");
    if (card.poster) img.src = card.poster;
    text("movie", card.title);
    text(
      "meta",
      [card.year, card.runtime && card.runtime + " min"]
        .filter(Boolean)
        .join(" · "),
    );
    text("genre", card.genres.join(" · "));
    text("vault", (card.vault || "Movie #" + card.id) + " ↗");
    $("vault").href = "/ui/movies/" + card.id;
    $("source").removeAttribute("href");
    const tmdb = Number.isSafeInteger(card.tmdb) && card.tmdb > 0;
    visible("source", !!card.imdb || tmdb);
    text("source", card.imdb ? "IMDb ↗" : "TMDb ↗");
    if (tmdb)
      $("source").href = "https://www.themoviedb.org/movie/" + card.tmdb;
    if (card.imdb)
      $("source").href = "https://www.imdb.com/title/" + card.imdb + "/";
    text("current", card.level ? "Now · " + label(card.level) : "Unrated");
    for (const b of choices)
      b.setAttribute("aria-pressed", String(b.dataset.choice === card.level));
    visible("clear", editing && !!card.level);
    visible("back", editing);
    visible("skip", !editing);
    visible("hint", !editing);
    text(
      "keys",
      editing ? "Keys 1–4 to change" : "Keys 1–4 to rate · S to skip",
    );
    visible("card", true);
    busy(false);

    $("movie").focus({ preventScroll: true });
  }
  $("art").onload = () => {
    $("art").hidden = !$("art").naturalWidth;
  };
  $("art").onerror = () => {
    $("art").hidden = true;
  };
  async function requestCard(id, options = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 12000);
    try {
      const response = await fetch("/ui/movies/health/gore/" + id, {
        ...options,
        signal: controller.signal,
        cache: "no-store",
        redirect: "error",
      });
      return {
        status: response.status,
        data: response.ok ? await response.json() : null,
      };
    } finally {
      clearTimeout(timer);
    }
  }
  async function load(id = queue[0], edit = false) {
    target = id;
    editing = edit;
    card = null;
    busy(true);
    visible("problem", false);
    visible("done", false);
    if (editing) visible("card", false);
    progress();
    if (!id) {
      visible("card", false);
      visible("done", true);
      $("done").querySelector("p").textContent = skips.size
        ? "Skipped titles are still unrated."
        : "No more unrated titles in this pass.";
      visible("again", skips.size > 0);
      busy(false);
      $("done").querySelector("h2").focus();
      return;
    }
    try {
      const { status, data } = await requestCard(id);
      if (status !== 200 || data.id !== id || !data.revision) throw Error();
      if (!edit && data.level !== null) {
        queue.shift();
        updateHistory(data);
        editing = true;
        progress();
        text(
          "notice",
          "Current label · " +
            label(data.level) +
            ". Review before changing it.",
        );
      }
      render(data);
    } catch {
      visible("card", false);
      fail("Card unavailable. Check your connection, access or Vault Health.");
    }
  }
  function updateHistory(data) {
    const i = history.findIndex((x) => x.id === data.id);
    if (i >= 0) history.splice(i, 1);
    history.unshift({ ...data, reviewed: true });
  }
  async function save(level) {
    if (!card || loading || $("history").open || performance.now() < readyAt)
      return;
    if (level === (card.level || "unknown")) {
      text("notice", "Already " + label(level) + ". No changes made.");
      return;
    }
    readyAt = performance.now() + 320;
    busy(true);
    text("notice", "Saving " + card.title + "…");
    try {
      const { status, data: saved } = await requestCard(card.id, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ level, revision: card.revision }),
      });
      if (status === 409)
        return fail(
          "Couldn’t save this version. Reload to check the latest label.",
        );
      if (status !== 200) throw Error();
      if (
        saved.id !== card.id ||
        saved.level !== (level === "unknown" ? null : level)
      )
        throw Error();
      updateHistory({ ...card, level: saved.level });
      queue = queue.filter((id) => id !== card.id);
      if (skips.delete(card.id)) remember();
      text("notice", "✓ Saved " + label(saved.level) + " · " + card.title);
      return load();
    } catch {
      fail("Save unconfirmed. Reload this card to check before trying again.");
    }
  }
  function skip() {
    if (loading) return;
    if (!editing) {
      readyAt = performance.now() + 320;
      skips.add(queue.shift());
      remember();
    }
    text(
      "notice",
      editing ? "Back to your pass." : "Skipped · Label unchanged",
    );
    load();
  }
  function drawHistory() {
    const list = $("recent");
    list.replaceChildren();
    const query = $("find").value.trim().toLowerCase();
    let older = false;
    for (const item of history) {
      const title = [item.title, item.year].filter(Boolean).join(" · ");
      if (!title.toLowerCase().includes(query)) continue;
      if (!item.reviewed && !older) {
        const group = document.createElement("p");
        group.textContent = "Earlier labels · Review date unknown";
        list.append(group);
        older = true;
      }
      const button = document.createElement("button");
      const level = document.createElement("span");
      button.textContent = title;
      level.textContent = label(item.level) + " · Edit";
      button.append(level);
      button.onclick = () => {
        $("history").close();
        text("notice", "Editing a label · Your place is saved");
        load(item.id, true);
      };
      list.append(button);
    }
    if (!list.childElementCount)
      list.textContent = query
        ? "No matching titles."
        : "No reviewed titles yet.";
  }
  $("history-open").onclick = () => {
    $("find").value = "";
    drawHistory();
    $("history").showModal();
  };
  $("find").oninput = drawHistory;
  $("close").onclick = () => $("history").close();
  $("skip").onclick = () => {
    if (card && performance.now() >= readyAt) skip();
  };
  $("leave").onclick = $("back").onclick = skip;
  $("retry").onclick = () => {
    text("notice", "Checking current label…");
    load(target, editing);
  };
  $("skips").onclick = () => {
    if (loading || !skips.size) return;
    const [id] = skips;
    skips.delete(id);
    skips.add(id);
    remember();
    text("notice", "Skipped title · Your place is saved");
    load(id, true);
  };
  $("again").onclick = () => {
    queue = [...skips];
    skips.clear();
    remember();
    total = queue.length;
    text("notice", "Reviewing skipped titles");
    load();
  };
  for (const b of choices) b.onclick = () => save(b.dataset.choice);
  $("clear").onclick = () => save("unknown");
  document.addEventListener("keydown", (e) => {
    if (
      e.defaultPrevented ||
      e.repeat ||
      e.isComposing ||
      e.metaKey ||
      e.ctrlKey ||
      e.altKey ||
      e.shiftKey ||
      !card ||
      loading ||
      $("history").open ||
      e.target.isContentEditable ||
      e.target.closest("input, textarea, select, [role=textbox], dialog") ||
      document.querySelector("dialog[open], [aria-modal=true]:not([hidden])")
    )
      return;
    if (/^[1-4]$/.test(e.key)) choices[Number(e.key) - 1].click();
    else if (!editing && e.key.toLowerCase() === "s") $("skip").click();
    else return;
    e.preventDefault();
  });
  text("notice", "");
  load();
})();
