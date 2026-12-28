(function () {
  const RETURN_STATE_KEY = "movies:returnState";

  const normaliseResultUrl = (href) => {
    const url = new URL(href, window.location.href);
    url.hash = "";
    return url.toString();
  };

  const readReturnState = () => {
    try {
      const raw = window.sessionStorage?.getItem(RETURN_STATE_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  };

  const saveReturnState = (movieId = "") => {
    try {
      window.sessionStorage?.setItem(
        RETURN_STATE_KEY,
        JSON.stringify({
          url: normaliseResultUrl(window.location.href),
          scrollY: Math.max(0, Number(window.scrollY) || 0),
          movieId: movieId ? String(movieId) : "",
        }),
      );
    } catch {
      // Storage can be unavailable in private or restricted browsing modes.
    }
  };

  const shouldCaptureReturnState = (event, link) =>
    !event.defaultPrevented &&
    event.button === 0 &&
    !event.metaKey &&
    !event.ctrlKey &&
    !event.shiftKey &&
    !event.altKey &&
    link?.target !== "_blank" &&
    !link?.hasAttribute?.("download");

  const restoreReturnState = (root = document) => {
    const state = readReturnState();
    if (!state || state.url !== normaliseResultUrl(window.location.href))
      return;
    try {
      window.sessionStorage?.removeItem(RETURN_STATE_KEY);
    } catch {
      // Continue with the in-memory snapshot when storage cleanup is blocked.
    }
    const restore = () => {
      window.scrollTo?.(0, Math.max(0, Number(state.scrollY) || 0));
      if (!state.movieId) return;
      const card = Array.from(
        root.querySelectorAll?.("[data-movie-id]") || [],
      ).find((item) => item.dataset.movieId === String(state.movieId));
      const target = card?.querySelector?.("[data-movie-detail-link]") || card;
      target?.focus?.({ preventScroll: true });
    };
    if (typeof window.requestAnimationFrame === "function") {
      window.requestAnimationFrame(() => window.requestAnimationFrame(restore));
    } else {
      restore();
    }
  };

  const buildClearFilterUrl = (href, key) => {
    const url = new URL(href);
    if (key === "q") {
      url.searchParams.delete("q");
    }
    if (key === "preset") {
      url.searchParams.delete("preset");
    }
    url.searchParams.set("_filters", "1");
    url.searchParams.set("page", "1");
    return url.toString();
  };

  const buildClearAllFiltersUrl = (href) => {
    const url = new URL(href);
    [
      "q",
      "preset",
      "genres",
      "moods",
      "year_min",
      "year_max",
      "runtime_min",
      "runtime_max",
      "actor_id",
      "director_id",
      "collection",
      "story_group",
      "owned_4k",
      "imdb_min",
      "rt_min",

      "semantic",
      "page",
    ].forEach((key) => url.searchParams.delete(key));
    url.searchParams.set("_filters", "1");
    url.searchParams.set("page", "1");
    return url.toString();
  };

  const applyFormValuesToUrl = (url, values = {}) => {
    [
      "q",
      "preset",
      "genres",
      "moods",
      "year_min",
      "year_max",
      "runtime_min",
      "runtime_max",
      "actor_id",
      "director_id",
      "collection",
      "story_group",
      "owned_4k",
      "imdb_min",
      "rt_min",

      "semantic",
      "view",
    ].forEach((key) => {
      const value = values[key];
      if (value) {
        url.searchParams.set(key, value);
      } else {
        url.searchParams.delete(key);
      }
    });
  };

  const buildTableSortUrl = (
    href,
    { asc = "", currentOrder = "", desc = "", values = {} } = {},
  ) => {
    const url = new URL(href);
    if (Object.keys(values).length > 0) {
      applyFormValuesToUrl(url, values);
    }
    const activeOrder = currentOrder || url.searchParams.get("order_by") || "";
    const nextOrder = activeOrder === asc ? desc : asc;
    if (nextOrder) url.searchParams.set("order_by", nextOrder);
    url.searchParams.set("view", "list");
    url.searchParams.set("_filters", "1");
    url.searchParams.set("page", "1");
    return url.toString();
  };

  const buildFormSubmitUrl = (form, href) => {
    const url = new URL(form.getAttribute("action") || href, href);
    url.search = "";
    new FormData(form).forEach((value, key) => {
      const text = String(value);
      if (text || key === "_filters" || key === "page") {
        url.searchParams.set(key, text);
      }
    });
    url.hash = "results";
    return url.toString();
  };

  const buildLibraryRequestUrl = (href) => {
    const url = new URL(href, window.location.href);
    url.searchParams.set("_filters", "1");
    if (!url.searchParams.get("page")) {
      url.searchParams.set("page", "1");
    }
    return url.toString();
  };

  const canLoadLibraryInline = () =>
    typeof window.fetch === "function" &&
    typeof window.DOMParser === "function" &&
    typeof window.AbortController === "function" &&
    typeof window.history?.pushState === "function";

  const buildPickParams = (values = {}) => {
    const params = new URLSearchParams();
    [
      "q",
      "genres",
      "moods",
      "year_min",
      "year_max",
      "runtime_min",
      "runtime_max",
      "actor_id",
      "director_id",
      "collection",
      "story_group",
      "owned_4k",
      "imdb_min",
      "rt_min",
    ].forEach((key) => {
      const value = values[key];
      if (value !== undefined && value !== null && String(value).trim()) {
        params.set(key, String(value).trim());
      }
    });
    return params;
  };

  const parseCsv = (value = "") =>
    value
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);

  const formatPresetName = (value = "") =>
    value
      .split("-")
      .filter(Boolean)
      .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
      .join(" ");

  const buildPendingSummary = ({
    genres = [],
    moods = [],
    presetName = "",
    runtimeMax = "",
    yearLabel = "",
  } = {}) => {
    const items = [];
    if (presetName) {
      items.push({ kind: "preset", label: `Fliclist: ${presetName}` });
    }
    genres.forEach((genre) => items.push({ kind: "genre", label: genre }));
    moods.forEach((mood) => items.push({ kind: "mood", label: mood }));
    if (yearLabel) items.push({ kind: "year", label: yearLabel });
    if (runtimeMax) {
      items.push({ kind: "runtime", label: `≤ ${runtimeMax} min` });
    }
    return items;
  };

  const formatApplyLabel = (count) => {
    if (!count) return "Show results";
    return `Show results · ${count} ${count === 1 ? "filter" : "filters"}`;
  };

  const emptyFilterState = () => ({
    genres: [],
    moods: [],
    presetName: "",
    runtimeMax: "",
    yearMax: "",
    yearMin: "",
  });

  const shouldShowCustomControl = ({
    hasPresetMatch = false,
    selected = false,
    value = "",
  } = {}) => selected || Boolean(value && !hasPresetMatch);

  window.VaultLibrarySupport = {
    buildPickParams,
    buildClearAllFiltersUrl,
    buildClearFilterUrl,
    buildFormSubmitUrl,
    buildLibraryRequestUrl,
    buildTableSortUrl,
    buildPendingSummary,
    canLoadLibraryInline,
    emptyFilterState,
    formatApplyLabel,
    formatPresetName,
    parseCsv,
    shouldShowCustomControl,
    normaliseResultUrl,
    restoreReturnState,
    saveReturnState,
    shouldCaptureReturnState,
  };

  const initLibraryPage = (root = document) => {
    const shell = root.matches?.("[data-results-shell]")
      ? root
      : root.querySelector?.("[data-results-shell]");
    if (!shell || shell.dataset.libraryInitialized === "true") return;
    shell.dataset.libraryInitialized = "true";

    const form = document.getElementById("filters-form");
    const browseInputs = Array.from(
      form?.querySelectorAll("[data-browse-filter]") || [],
    );
    const browseInput = (key) =>
      browseInputs.find((input) => input.dataset.browseFilter === key);
    const setBrowseInputValue = (input, value) => {
      input.value = value;
      if (input.name === "owned_4k") input.disabled = !value;
    };
    const disposeHints = window.VaultSearchExamples?.init(shell);
    document
      .querySelector("[data-owned-4k-toggle]")
      ?.addEventListener("click", () => {
        const input = browseInput("owned_4k");
        if (!input) return;
        setBrowseInputValue(input, input.value ? "" : "1");
        loadLibraryUrl(buildFormSubmitUrl(form, window.location.href));
      });
    const dialog = document.querySelector("[data-filters-dialog]");
    const searchInput = document.getElementById("search-q");
    const genresInput = document.getElementById("genres-input");
    const moodsInput = document.getElementById("moods-input");
    const yearMinInput = document.getElementById("year-min-input");
    const yearMaxInput = document.getElementById("year-max-input");
    const runtimeInput = document.getElementById("runtime-max-input");
    const presetInput = document.getElementById("preset-input");
    const applyButton = document.querySelector("[data-filters-apply]");
    const resetButton = document.querySelector("[data-filters-reset]");
    const summary = document.querySelector("[data-filters-summary]");
    const summaryEmpty = document.querySelector("[data-filters-summary-empty]");
    const yearCustom = document.getElementById("year-custom");
    const yearCustomMin = document.getElementById("year-custom-min");
    const yearCustomMax = document.getElementById("year-custom-max");
    const runtimeCustom = document.getElementById("runtime-custom");
    const runtimeCustomInput = document.getElementById("runtime-custom-input");
    const genreButtons = Array.from(
      document.querySelectorAll(
        '[data-filter-group="genres"] [data-filter-value]',
      ),
    );
    const moodButtons = Array.from(
      document.querySelectorAll(
        '[data-filter-group="moods"] [data-filter-value]',
      ),
    );
    const yearButtons = Array.from(
      document.querySelectorAll("[data-year-range]"),
    );
    const runtimeButtons = Array.from(
      document.querySelectorAll("[data-runtime-max]"),
    );
    const presetButtons = Array.from(
      document.querySelectorAll(".chip-preset[data-filters]"),
    );
    const selectedGenres = new Set(parseCsv(genresInput?.value || ""));
    const selectedMoods = new Set(parseCsv(moodsInput?.value || ""));
    let pendingPresetName = formatPresetName(presetInput?.value || "");
    let yearCustomSelected = false;
    let runtimeCustomSelected = false;
    let activeLibraryRequest = null;

    const status = shell.querySelector("[data-library-results-status]");

    const setLibraryStatus = (message, { error = false } = {}) => {
      if (!status) return;
      status.textContent = message;
      status.hidden = false;
      status.classList.toggle("is-error", error);
    };

    const setLibraryBusy = (message) => {
      shell.classList.add("is-loading");
      shell.setAttribute("aria-busy", "true");
      setLibraryStatus(message);
    };

    const loadLibraryUrl = async (
      href,
      { message = "Updating results…", replace = false } = {},
    ) => {
      if (!canLoadLibraryInline()) {
        window.location.assign(href);
        return;
      }

      const url = buildLibraryRequestUrl(href);
      activeLibraryRequest?.abort();
      activeLibraryRequest = new AbortController();
      setLibraryBusy(message);

      try {
        const response = await fetch(url, {
          headers: { Accept: "text/html" },
          signal: activeLibraryRequest.signal,
        });
        if (
          response.status === 429 &&
          new URL(url).searchParams.get("semantic") === "1"
        ) {
          throw new Error("Smart search rate limit");
        }
        if (!response.ok) throw new Error("Library results request failed");

        const html = await response.text();
        const doc = new DOMParser().parseFromString(html, "text/html");
        const nextShell = doc.querySelector("[data-results-shell]");
        if (!nextShell) throw new Error("Library results shell missing");

        const importedShell = document.importNode(nextShell, true);
        disposeHints?.();
        shell.replaceWith(importedShell);
        if (replace) {
          window.history.replaceState({}, "", url);
        } else {
          window.history.pushState({}, "", url);
        }
        window.VaultCardReviewFlagSupport?.initCardReviewFlags?.(importedShell);
        initLibraryPage(importedShell);
      } catch (error) {
        if (error.name === "AbortError") return;
        shell.classList.remove("is-loading");
        shell.removeAttribute("aria-busy");
        setLibraryStatus(
          error.message === "Smart search rate limit"
            ? "Smart search is temporarily limited. Try again later or switch it off to use keyword search."
            : "Could not update results. Try again.",
          { error: true },
        );
      }
    };

    window.VaultLibrarySupport.loadLibraryUrl = loadLibraryUrl;
    if (!window.VaultLibrarySupport.popstateBound) {
      window.VaultLibrarySupport.popstateBound = true;
      window.addEventListener("popstate", () => {
        window.VaultLibrarySupport.loadLibraryUrl?.(window.location.href, {
          message: "Updating results…",
          replace: true,
        });
      });
    }

    const clearPendingPreset = () => {
      pendingPresetName = "";
      if (presetInput) presetInput.value = "";
    };

    const getMatchingYearButton = () => {
      const minimum = yearMinInput?.value || "";
      const maximum = yearMaxInput?.value || "";
      return yearButtons.find((button) => {
        const range = button.dataset.yearRange || "";
        if (range === "custom") return false;
        const [rangeMin = "", rangeMax = ""] = range.split("-");
        return rangeMin === minimum && rangeMax === maximum;
      });
    };

    const getMatchingRuntimeButton = () => {
      const value = runtimeInput?.value || "";
      return runtimeButtons.find((button) => {
        const presetValue = button.dataset.runtimeMax || "";
        return presetValue !== "custom" && presetValue === value;
      });
    };

    const getYearLabel = () => {
      const minimum = yearMinInput?.value || "";
      const maximum = yearMaxInput?.value || "";
      if (!minimum && !maximum) return "";
      const match = getMatchingYearButton();
      if (match?.dataset.yearLabel) return match.dataset.yearLabel;
      return `${minimum || "Any"}–${maximum || "Now"}`;
    };

    const syncControls = () => {
      genreButtons.forEach((button) => {
        button.classList.toggle(
          "is-active",
          selectedGenres.has(button.dataset.filterValue),
        );
      });
      moodButtons.forEach((button) => {
        button.classList.toggle(
          "is-active",
          selectedMoods.has(button.dataset.filterValue),
        );
      });

      const matchingYearButton = getMatchingYearButton();
      const hasYear = Boolean(yearMinInput?.value || yearMaxInput?.value);
      yearCustomSelected = shouldShowCustomControl({
        hasPresetMatch: Boolean(matchingYearButton),
        selected: yearCustomSelected,
        value: hasYear,
      });
      yearButtons.forEach((button) => {
        const isCustom = button.dataset.yearRange === "custom";
        button.classList.toggle(
          "is-active",
          isCustom
            ? yearCustomSelected
            : !yearCustomSelected && button === matchingYearButton,
        );
      });
      yearCustom?.toggleAttribute("hidden", !yearCustomSelected);
      if (yearCustomSelected) {
        if (yearCustomMin) yearCustomMin.value = yearMinInput?.value || "";
        if (yearCustomMax) yearCustomMax.value = yearMaxInput?.value || "";
      }

      const matchingRuntimeButton = getMatchingRuntimeButton();
      const hasRuntime = Boolean(runtimeInput?.value);
      runtimeCustomSelected = shouldShowCustomControl({
        hasPresetMatch: Boolean(matchingRuntimeButton),
        selected: runtimeCustomSelected,
        value: hasRuntime,
      });
      runtimeButtons.forEach((button) => {
        const isCustom = button.dataset.runtimeMax === "custom";
        button.classList.toggle(
          "is-active",
          isCustom
            ? runtimeCustomSelected
            : !runtimeCustomSelected && button === matchingRuntimeButton,
        );
      });
      runtimeCustom?.toggleAttribute("hidden", !runtimeCustomSelected);
      if (runtimeCustomSelected && runtimeCustomInput) {
        runtimeCustomInput.value = runtimeInput?.value || "";
      }

      presetButtons.forEach((button) => {
        const presetKey = button.dataset.presetKey || "";
        button.classList.toggle(
          "is-active",
          presetKey
            ? presetInput?.value === presetKey
            : button.dataset.presetName === pendingPresetName,
        );
      });
    };

    const renderSummary = () => {
      const items = buildPendingSummary({
        genres: Array.from(selectedGenres),
        moods: Array.from(selectedMoods),
        presetName: pendingPresetName,
        runtimeMax: runtimeInput?.value || "",
        yearLabel: getYearLabel(),
      });
      for (const input of browseInputs)
        if (input.value) {
          items.push({ kind: "genre", label: input.dataset.label });
        }
      if (summary) {
        summary.replaceChildren(
          ...items.map((item) => {
            const chip = document.createElement("span");
            chip.className = `filters-pending__chip filters-pending__chip--${item.kind}`;
            chip.textContent = item.label;
            return chip;
          }),
        );
      }
      if (summaryEmpty) summaryEmpty.hidden = items.length > 0;
      if (resetButton) {
        resetButton.disabled =
          items.length === 0 && !yearCustomSelected && !runtimeCustomSelected;
      }
      if (applyButton) applyButton.textContent = formatApplyLabel(items.length);
    };

    const syncFilterUi = () => {
      syncControls();
      renderSummary();
    };

    const recordEvent = (eventName, options = {}) => {
      const payload = {
        event_name: eventName,
        page: "library",
        ...options,
      };
      fetch("/ui/events", {
        method: "POST",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
        keepalive: true,
      }).catch(() => {});
    };

    const dialogController = window.VaultDialog?.bind(dialog, {
      bodyClass: "filters-open",
      closeSelector: "[data-filters-close]",
      initialFocus:
        "[data-dialog-initial-focus], [data-filter-value], [data-year-range], [data-runtime-max], [data-filters-apply]",
    });

    const openFilters = (event) => {
      if (!dialogController) return;
      syncFilterUi();
      dialogController.open(event?.currentTarget);
    };

    const closeFilters = () => {
      dialogController?.close();
    };

    document
      .querySelector("[data-filters-open]")
      ?.addEventListener("click", openFilters);

    genreButtons.forEach((button) => {
      const value = button.dataset.filterValue;
      button.addEventListener("click", () => {
        if (selectedGenres.has(value)) {
          selectedGenres.delete(value);
        } else {
          selectedGenres.add(value);
        }
        genresInput.value = Array.from(selectedGenres).join(", ");
        clearPendingPreset();
        syncFilterUi();
      });
    });
    moodButtons.forEach((button) => {
      const value = button.dataset.filterValue;
      button.addEventListener("click", () => {
        if (selectedMoods.has(value)) {
          selectedMoods.delete(value);
        } else {
          selectedMoods.add(value);
        }
        moodsInput.value = Array.from(selectedMoods).join(", ");
        clearPendingPreset();
        syncFilterUi();
      });
    });

    yearButtons.forEach((button) => {
      button.addEventListener("click", () => {
        const range = button.dataset.yearRange || "";
        if (range === "custom") {
          yearCustomSelected = true;
          clearPendingPreset();
          syncFilterUi();
          yearCustomMin?.focus();
          return;
        }
        const [minimum = "", maximum = ""] = range.split("-");
        yearMinInput.value = minimum;
        yearMaxInput.value = maximum;
        yearCustomSelected = false;
        clearPendingPreset();
        syncFilterUi();
      });
    });
    yearCustomMin?.addEventListener("input", (event) => {
      yearMinInput.value = event.target.value;
      yearCustomSelected = true;
      clearPendingPreset();
      syncFilterUi();
    });
    yearCustomMax?.addEventListener("input", (event) => {
      yearMaxInput.value = event.target.value;
      yearCustomSelected = true;
      clearPendingPreset();
      syncFilterUi();
    });

    runtimeButtons.forEach((button) => {
      button.addEventListener("click", () => {
        const value = button.dataset.runtimeMax || "";
        if (value === "custom") {
          runtimeCustomSelected = true;
          clearPendingPreset();
          syncFilterUi();
          runtimeCustomInput?.focus();
          return;
        }
        runtimeInput.value = value;
        runtimeCustomSelected = false;
        clearPendingPreset();
        syncFilterUi();
      });
    });
    runtimeCustomInput?.addEventListener("input", (event) => {
      runtimeInput.value = event.target.value;
      runtimeCustomSelected = true;
      clearPendingPreset();
      syncFilterUi();
    });

    presetButtons.forEach((button) => {
      button.addEventListener("click", () => {
        const presetKey = button.dataset.presetKey || "";
        if (presetKey) {
          if (presetInput) presetInput.value = presetKey;
          pendingPresetName =
            button.dataset.presetName || formatPresetName(presetKey);
          syncFilterUi();
          loadLibraryUrl(buildFormSubmitUrl(form, window.location.href), {
            message: `Loading ${pendingPresetName}…`,
          });
          return;
        }
        let filters = {};
        try {
          filters = JSON.parse(button.dataset.filters || "{}");
        } catch {
          return;
        }
        selectedGenres.clear();
        (filters.genres || []).forEach((genre) => selectedGenres.add(genre));
        genresInput.value = Array.from(selectedGenres).join(", ");
        selectedMoods.clear();
        (filters.moods || []).forEach((mood) => selectedMoods.add(mood));
        if (moodsInput) moodsInput.value = Array.from(selectedMoods).join(", ");
        if (searchInput && Object.prototype.hasOwnProperty.call(filters, "q")) {
          searchInput.value = filters.q || "";
        }
        yearMinInput.value = filters.year_min || "";
        yearMaxInput.value = filters.year_max || "";
        runtimeInput.value = filters.runtime_max || "";
        if (presetInput) presetInput.value = "";
        pendingPresetName = button.dataset.presetName || "";
        yearCustomSelected = Boolean(
          (yearMinInput.value || yearMaxInput.value) &&
          !getMatchingYearButton(),
        );
        runtimeCustomSelected = Boolean(
          runtimeInput.value && !getMatchingRuntimeButton(),
        );
        const orderSelect = document.getElementById("order-by");
        const keywordOrder = document.getElementById("keyword-order");
        if (filters.order_by) {
          if (keywordOrder) keywordOrder.value = filters.order_by;
          else if (orderSelect) orderSelect.value = filters.order_by;
        }
        syncFilterUi();
        loadLibraryUrl(buildFormSubmitUrl(form, window.location.href), {
          message: `Loading ${pendingPresetName || "preset"}…`,
        });
      });
    });

    resetButton?.addEventListener("click", () => {
      browseInputs.forEach((input) => setBrowseInputValue(input, ""));
      selectedGenres.clear();
      selectedMoods.clear();
      if (genresInput) genresInput.value = "";
      if (moodsInput) moodsInput.value = "";
      if (yearMinInput) yearMinInput.value = "";
      if (yearMaxInput) yearMaxInput.value = "";
      if (runtimeInput) runtimeInput.value = "";
      if (presetInput) presetInput.value = "";
      if (yearCustomMin) yearCustomMin.value = "";
      if (yearCustomMax) yearCustomMax.value = "";
      if (runtimeCustomInput) runtimeCustomInput.value = "";
      pendingPresetName = "";
      yearCustomSelected = false;
      runtimeCustomSelected = false;
      syncFilterUi();
    });

    syncFilterUi();

    const clearFilter = (key, value) => {
      const browse = browseInput(key);
      if (browse) setBrowseInputValue(browse, "");
      if (key === "q") {
        const nextUrl = buildClearFilterUrl(window.location.href, "q");
        loadLibraryUrl(nextUrl, { message: "Clearing search…" });
        return;
      }
      if (key === "preset") {
        if (presetInput) presetInput.value = "";
        const nextUrl = buildClearFilterUrl(window.location.href, "preset");
        loadLibraryUrl(nextUrl, { message: "Clearing fliclist…" });
        return;
      }
      if (key === "genre") {
        selectedGenres.delete(value);
        genresInput.value = Array.from(selectedGenres).join(", ");
      }
      if (key === "mood" && moodsInput) {
        selectedMoods.delete(value);
        moodsInput.value = Array.from(selectedMoods).join(", ");
      }
      if (key === "year") {
        yearMinInput.value = "";
        yearMaxInput.value = "";
      }
      if (key === "runtime") runtimeInput.value = "";
      if (form) {
        loadLibraryUrl(buildFormSubmitUrl(form, window.location.href), {
          message: "Updating results…",
        });
      }
    };
    document.querySelectorAll("[data-clear-filter]").forEach((button) => {
      button.addEventListener("click", () =>
        clearFilter(button.dataset.clearFilter, button.dataset.filterValue),
      );
    });
    document
      .getElementById("clear-active-filters")
      ?.addEventListener("click", () => {
        loadLibraryUrl(buildClearAllFiltersUrl(window.location.href), {
          message: "Clearing filters…",
        });
      });

    form?.addEventListener("submit", (event) => {
      const hasFilters = Boolean(
        genresInput?.value ||
        moodsInput?.value ||
        yearMinInput?.value ||
        yearMaxInput?.value ||
        runtimeInput?.value ||
        presetInput?.value ||
        browseInputs.some((input) => Boolean(input.value)),
      );
      recordEvent(
        document.getElementById("search-q")?.value
          ? "library_search_submitted"
          : "filters_applied",
        { context: hasFilters ? "filtered" : "all" },
      );
      if (canLoadLibraryInline()) {
        event.preventDefault();
        closeFilters();
        loadLibraryUrl(buildFormSubmitUrl(form, window.location.href), {
          message: document.getElementById("search-q")?.value
            ? "Searching library…"
            : "Updating results…",
        });
      }
    });

    document.querySelectorAll("[data-view-change]").forEach((link) => {
      link.addEventListener("click", (event) => {
        recordEvent("view_changed", { context: link.dataset.viewChange });
        if (!canLoadLibraryInline()) return;
        event.preventDefault();
        loadLibraryUrl(link.href, { message: "Changing view…" });
      });
    });
    document.getElementById("order-by")?.addEventListener("change", (event) => {
      recordEvent("sort_changed", { context: event.currentTarget.value });
      loadLibraryUrl(buildFormSubmitUrl(form, window.location.href), {
        message: "Sorting results…",
      });
    });
    document.querySelectorAll("[data-table-sort]").forEach((button) => {
      button.addEventListener("click", () => {
        const values = {};
        if (form) {
          new FormData(form).forEach((value, key) => {
            values[key] = String(value);
          });
        }
        const nextUrl = buildTableSortUrl(window.location.href, {
          asc: button.dataset.orderByAsc,
          currentOrder: document.getElementById("order-by")?.value || "",
          desc: button.dataset.orderByDesc,
          values,
        });
        recordEvent("sort_changed", { context: button.dataset.orderByAsc });
        loadLibraryUrl(nextUrl, { message: "Sorting results…" });
      });
    });
    document.querySelectorAll("[data-results-pager] a").forEach((link) => {
      link.addEventListener("click", (event) => {
        if (link.getAttribute("aria-disabled") === "true") {
          event.preventDefault();
          return;
        }
        if (!canLoadLibraryInline()) return;
        event.preventDefault();
        loadLibraryUrl(link.href, { message: "Loading page…" });
      });
    });
    document.querySelectorAll("[data-movie-detail-link]").forEach((link) => {
      link.addEventListener("click", (event) => {
        if (!shouldCaptureReturnState(event, link)) return;
        const card = link.closest("[data-movie-id]");
        saveReturnState(card?.dataset.movieId || "");
        recordEvent("movie_details_opened", {
          movie_id: Number(card?.dataset.movieId),
          context: link.dataset.eventContext,
        });
      });
    });

    if (!window.VaultLibrarySupport.preferenceEventBound) {
      window.VaultLibrarySupport.preferenceEventBound = true;
      document.addEventListener("vault:preference-updated", (event) => {
        recordEvent("preference_toggled", {
          movie_id: event.detail.movieId,
          context: event.detail.type,
        });
      });
    }

    const pickButton = document.getElementById("pick-button");
    pickButton?.addEventListener("click", async () => {
      if (pickButton.disabled) return;
      const releaseBusy =
        typeof window.setVaultBusy === "function"
          ? window.setVaultBusy("Vault is choosing a movie…", { delay: 0 })
          : () => {};
      pickButton.disabled = true;
      pickButton.classList.add("is-busy");
      pickButton.setAttribute("aria-busy", "true");
      pickButton.setAttribute("aria-label", "Choosing a random trusted movie");
      const busyStartedAt = Date.now();
      let navigating = false;
      try {
        recordEvent("random_pick_requested", { context: "toolbar" });
        const params = buildPickParams({
          q: searchInput?.value || "",
          genres: Array.from(selectedGenres).join(", "),
          moods: moodsInput?.value || "",
          year_min: yearMinInput?.value || "",
          year_max: yearMaxInput?.value || "",
          runtime_max: runtimeInput?.value || "",
          ...Object.fromEntries(
            browseInputs.map((input) => [input.name, input.value]),
          ),
        });
        const response = await fetch(`/movies/picks?${params.toString()}`);
        if (response.status === 404) {
          window.showToast?.("Nothing matched—try widening the filters.");
          return;
        }
        if (!response.ok) {
          window.showToast?.("The Vault couldn’t choose right now. Try again.");
          return;
        }
        const movie = await response.json();
        await fetch(`/movies/picks/${movie.id}/memory`, { method: "POST" });
        const remainingBusyTime = 650 - (Date.now() - busyStartedAt);
        if (remainingBusyTime > 0) {
          await new Promise((resolve) =>
            window.setTimeout(resolve, remainingBusyTime),
          );
        }
        navigating = true;
        window.location.href = `/ui/movies/${movie.id}`;
      } catch {
        window.showToast?.("The Vault couldn’t connect. Try again.");
      } finally {
        if (!navigating) {
          releaseBusy();
          pickButton.disabled = false;
          pickButton.classList.remove("is-busy");
          pickButton.removeAttribute("aria-busy");
          pickButton.setAttribute("aria-label", "Random trusted movie");
        }
      }
    });
  };

  window.VaultLibrarySupport.initLibraryPage = initLibraryPage;

  document.addEventListener("DOMContentLoaded", () => {
    initLibraryPage(document);
    restoreReturnState(document);
  });
})();
