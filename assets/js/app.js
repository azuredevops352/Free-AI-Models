(() => {
  "use strict";

  const CONFIG = window.SITE_CONFIG || {};
  const CAPS = [
    { key: "reasoning", label: "Reasoning" },
    { key: "tool_calling", label: "Tool calling" },
    { key: "vision", label: "Vision" },
    { key: "thinking", label: "Thinking" },
  ];

  const ICONS = {
    reasoning:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a6 6 0 0 0-4 10.5V16h8v-2.5A6 6 0 0 0 12 3Z"/><path d="M9 19h6"/><path d="M10 22h4"/></svg>',
    tool_calling:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7 9l3 3-3 3"/><path d="M13 15h4"/></svg>',
    vision:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>',
    thinking:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3Z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15Z"/></svg>',
    copy:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2.5"/><path d="M5 15V6.5A2.5 2.5 0 0 1 7.5 4H15"/></svg>',
    external:
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6"/><path d="M20 4l-9 9"/><path d="M19 14v4.5A1.5 1.5 0 0 1 17.5 20h-12A1.5 1.5 0 0 1 4 18.5v-12A1.5 1.5 0 0 1 5.5 5H10"/></svg>',
  };

  const state = {
    models: [],
    query: "",
    provider: "",
    caps: new Set(),
    sort: "provider",
    generatedAt: null,
    totalFetched: 0,
    loaded: false,
    view: "directory",
    setView: null,
    providers: {},
    modelIcons: {},
    providerIcons: {},
  };

  const $ = (id) => document.getElementById(id);
  const els = {
    stats: $("hero-stats"),
    updatedAt: $("updated-at"),
    search: $("search"),
    clearSearch: $("clear-search"),
    provider: $("provider-filter"),
    sort: $("sort-by"),
    capFilters: $("capability-filters"),
    reset: $("reset-filters"),
    grid: $("models-grid"),
    empty: $("empty-state"),
    emptyTitle: $("empty-title"),
    emptyText: $("empty-text"),
    emptyAction: $("empty-action"),
    resultCount: $("result-count"),
    tableBody: $("models-table-body"),
    tableCount: $("models-table-count"),
    showcaseGrid: $("showcase-grid"),
    showcaseEmpty: $("showcase-empty"),
    toast: $("toast"),
    year: $("year"),
  };

  /* ---------- helpers ---------- */

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (ch) => {
      switch (ch) {
        case "&":
          return "&amp;";
        case "<":
          return "&lt;";
        case ">":
          return "&gt;";
        case '"':
          return "&quot;";
        default:
          return "&#39;";
      }
    });
  }

  function providerHue(name) {
    let hash = 0;
    for (let i = 0; i < name.length; i += 1) {
      hash = (hash * 31 + name.charCodeAt(i)) >>> 0;
    }
    return hash % 360;
  }

  function modelSlug(model) {
    if (model && model.slug) return String(model.slug);
    return String((model && model.model_id) || "")
      .toLowerCase()
      .replace(/[^a-z0-9.-]+/g, "-")
      .replace(/^[-.]+|[-.]+$/g, "");
  }

  function modelUrl(model) {
    return `models/${encodeURIComponent(modelSlug(model))}.html`;
  }

  function capCount(model) {
    return CAPS.reduce((total, cap) => total + (model[cap.key] ? 1 : 0), 0);
  }

  function formatGeneratedAt(iso) {
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "Unknown";
    try {
      return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(
        date
      );
    } catch {
      return date.toLocaleDateString();
    }
  }

  function formatTokens(value) {
    const n = Number(value);
    if (!Number.isFinite(n) || n <= 0) return "—";
    return n.toLocaleString("en-US");
  }

  function formatInlineCode(value) {
    return escapeHtml(value).replace(/`([^`]+)`/g, "<code>$1</code>");
  }

  function websiteLabel(url) {
    try {
      return new URL(url).hostname.replace(/^www\./, "");
    } catch {
      return String(url || "");
    }
  }

  function modelIcon(modelId) {
    const config = state.modelIcons || {};
    const rules = Array.isArray(config.rules) ? config.rules : [];
    const id = String(modelId || "").toLowerCase();
    for (const rule of rules) {
      const needle = String(rule.match || "").toLowerCase();
      if (needle && id.includes(needle)) {
        return String(rule.icon || config.default || "");
      }
    }
    return String(config.default || "");
  }

  function providerIcon(provider) {
    const config = state.providerIcons || {};
    const icons = config.icons && typeof config.icons === "object" ? config.icons : config;
    return String(icons[provider] || "");
  }

  function showToast(message) {
    if (!els.toast) return;
    els.toast.textContent = message;
    els.toast.classList.add("is-visible");
    window.clearTimeout(showToast.timer);
    showToast.timer = window.setTimeout(() => {
      els.toast.classList.remove("is-visible");
    }, 1900);
  }

  async function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch {
        /* fall through to legacy copy */
      }
    }
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.top = "-1000px";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch {
      ok = false;
    }
    area.remove();
    return ok;
  }

  /* ---------- rendering ---------- */

  function renderCapFilters() {
    if (!els.capFilters) return;
    els.capFilters.innerHTML = CAPS.map(
      (cap) =>
        `<button class="filter-chip" type="button" data-cap="${cap.key}" aria-pressed="false">${ICONS[cap.key]}<span>${cap.label}</span></button>`
    ).join("");
  }

  function renderLegendIcons() {
    document.querySelectorAll(".legend-icon[data-cap]").forEach((el) => {
      const key = el.getAttribute("data-cap");
      if (ICONS[key]) el.innerHTML = ICONS[key];
    });
  }

  function renderStats() {
    if (!els.stats) return;
    const models = state.models;
    const uniqueModels = new Set(models.map((m) => m.model_id)).size;
    const providers = new Set(models.map((m) => m.provider)).size;
    const interactive = Boolean(els.grid);
    const parts = [
      `<div class="stat-pill"><span class="stat-value">${uniqueModels}</span><span class="stat-label">Models</span></div>`,
      `<div class="stat-pill"><span class="stat-value">${models.length}</span><span class="stat-label">Listings</span></div>`,
      `<div class="stat-pill"><span class="stat-value">${providers}</span><span class="stat-label">Providers</span></div>`,
      ...CAPS.map((cap) => {
        const count = new Set(
          models.filter((m) => m[cap.key]).map((m) => m.model_id)
        ).size;
        const inner = `<span class="stat-dot" aria-hidden="true"></span><span class="stat-value">${count}</span><span class="stat-label">${cap.label}</span>`;
        if (!interactive) {
          return `<div class="stat-pill" data-cap="${cap.key}">${inner}</div>`;
        }
        const pressed = state.caps.has(cap.key) ? "true" : "false";
        return `<button class="stat-pill" type="button" data-cap="${cap.key}" aria-pressed="${pressed}" title="Filter by ${cap.label}">${inner}</button>`;
      }),
    ];
    els.stats.innerHTML = parts.join("");
  }

  function renderProviderOptions() {
    if (!els.provider) return;
    const providers = [...new Set(state.models.map((m) => m.provider))]
      .filter(Boolean)
      .sort((a, b) => a.localeCompare(b));
    els.provider.innerHTML =
      '<option value="">All providers</option>' +
      providers
        .map((p) => `<option value="${escapeHtml(p)}">${escapeHtml(p)}</option>`)
        .join("");
    if (!providers.includes(state.provider)) state.provider = "";
    els.provider.value = state.provider;
  }

  function renderMeta() {
    if (!els.updatedAt) return;
    if (!state.generatedAt) {
      const n = new Set(state.models.map((m) => m.model_id)).size;
      els.updatedAt.textContent = `${n} unique model${n === 1 ? "" : "s"} indexed`;
      return;
    }
    const scanned = state.totalFetched
      ? ` · ${state.totalFetched} catalog entries scanned`
      : "";
    els.updatedAt.innerHTML = `Data refreshed <time datetime="${escapeHtml(
      state.generatedAt
    )}">${escapeHtml(formatGeneratedAt(state.generatedAt))}</time>${escapeHtml(
      scanned
    )}`;
  }

  function filteredModels() {
    const query = state.query.trim().toLowerCase();
    const list = state.models.filter((model) => {
      if (state.provider && model.provider !== state.provider) return false;
      for (const cap of state.caps) {
        if (!model[cap]) return false;
      }
      if (!query) return true;
      return `${model.provider || ""} ${model.model_id || ""}`
        .toLowerCase()
        .includes(query);
    });

    const byProvider = (a, b) =>
      String(a.provider || "").localeCompare(String(b.provider || "")) ||
      String(a.model_id || "").localeCompare(String(b.model_id || ""));
    const byModel = (a, b) =>
      String(a.model_id || "").localeCompare(String(b.model_id || "")) ||
      byProvider(a, b);

    if (state.sort === "model") list.sort(byModel);
    else if (state.sort === "capabilities") {
      list.sort((a, b) => capCount(b) - capCount(a) || byProvider(a, b));
    } else list.sort(byProvider);

    return list;
  }

  function cardHtml(model, index) {
    const provider = String(model.provider || "unknown");
    const modelId = String(model.model_id || "");
    const hue = providerHue(provider);
    const initial = provider.trim().charAt(0).toUpperCase() || "?";
    const count = capCount(model);
    const icon = modelIcon(modelId);
    const iconHtml = icon
      ? `<img class="model-icon" src="${escapeHtml(icon)}" alt="" width="18" height="18" loading="lazy">`
      : "";
    const pIcon = providerIcon(provider);
    const avatar = pIcon
      ? `<span class="provider-avatar has-icon" aria-hidden="true"><img src="${escapeHtml(pIcon)}" alt="" width="24" height="24" loading="lazy"></span>`
      : `<span class="provider-avatar" aria-hidden="true">${escapeHtml(initial)}</span>`;
    const chips = CAPS.map((cap) => {
      const on = Boolean(model[cap.key]);
      return `<span class="cap-chip ${on ? "is-on" : "is-off"}" data-cap="${cap.key}" title="${cap.label} ${
        on ? "supported" : "not supported"
      }">${ICONS[cap.key]}<span>${cap.label}</span></span>`;
    }).join("");

    const providerUrl = String(model.provider_url || "").trim();
    const action = providerUrl
      ? `<a class="copy-btn visit-btn" href="${escapeHtml(providerUrl)}" target="_blank" rel="noopener noreferrer" aria-label="Visit ${escapeHtml(provider)} website (opens in a new tab)">${ICONS.external}<span>Visit Website</span></a>`
      : `<button class="copy-btn" type="button" data-model="${escapeHtml(modelId)}" aria-label="Copy model ID ${escapeHtml(modelId)}">${ICONS.copy}<span>Copy model ID</span></button>`;

    return `
      <article class="model-card glass" style="--delay:${Math.min(index, 12) * 45}ms; --hue:${hue}">
        <div class="card-top">
          <div class="provider">
            ${avatar}
            <div class="provider-meta">
              <span class="provider-name" title="${escapeHtml(provider)}">${escapeHtml(provider)}</span>
              <span class="cap-count">${count}/${CAPS.length} capabilities</span>
            </div>
          </div>
          <span class="model-index" aria-hidden="true">#${String(index + 1).padStart(2, "0")}</span>
        </div>
        <h3 class="model-name"><a href="${escapeHtml(modelUrl(model))}">${iconHtml}<span>${escapeHtml(modelId)}</span></a></h3>
        <div class="cap-grid">${chips}</div>
        ${action}
      </article>`;
  }

  function tableRows(list) {
    return list
      .map((model) => {
        const provider = String(model.provider || "unknown");
        const meta = state.providers[provider] || {};
        const website = String(meta.website || model.provider_url || "").trim();
        return {
          provider,
          providerSlug: String(model.provider_slug || ""),
          modelId: String(model.model_id || ""),
          modelSlug: modelSlug(model),
          reasoning: Boolean(model.reasoning),
          tool_calling: Boolean(model.tool_calling),
          vision: Boolean(model.vision),
          thinking: Boolean(model.thinking),
          freeLimits: String(meta.free_limits || "Unknown"),
          contextWindow:
            Number(model.context_length) ||
            Number(model.max_input_tokens) ||
            0,
          maxOutput: Number(model.max_output_tokens) || 0,
          website,
        };
      })
      .sort(
        (a, b) =>
          a.provider.localeCompare(b.provider) ||
          a.modelId.localeCompare(b.modelId)
      );
  }

  function renderTable(list) {
    if (!els.tableBody) return;
    const rows = tableRows(Array.isArray(list) ? list : filteredModels());
    if (els.tableCount) {
      const unique = new Set(rows.map((row) => row.modelId)).size;
      els.tableCount.textContent = `${rows.length} listings · ${unique} unique models`;
    }
    if (!rows.length) {
      els.tableBody.innerHTML =
        '<tr><td colspan="10">No models match the current filters.</td></tr>';
      return;
    }
    els.tableBody.innerHTML = rows
      .map((row) => {
        const providerCell = row.providerSlug
          ? `<a href="providers/${encodeURIComponent(row.providerSlug)}.html">${escapeHtml(row.provider)}</a>`
          : escapeHtml(row.provider);
        const icon = modelIcon(row.modelId);
        const iconHtml = icon
          ? `<img class="model-icon" src="${escapeHtml(icon)}" alt="" width="18" height="18" loading="lazy">`
          : "";
        const modelCell = `<a class="model-link" href="${escapeHtml(modelUrl({ slug: row.modelSlug }))}">${iconHtml}<span>${escapeHtml(row.modelId)}</span></a>`;
        const capCells = CAPS.map((cap) => {
          const on = Boolean(row[cap.key]);
          return `<td class="cap-cell"><span class="${on ? "yes" : "no"}">${on ? "Yes" : "No"}</span></td>`;
        }).join("");
        const websiteCell = row.website
          ? `<a class="provider-url" href="${escapeHtml(row.website)}" target="_blank" rel="noopener noreferrer" title="${escapeHtml(row.website)}">${escapeHtml(websiteLabel(row.website))}${ICONS.external}</a>`
          : '<span class="no">Not listed</span>';
        return `<tr>
        <td class="provider-cell">${providerCell}</td>
        <td class="model-cell">${modelCell}</td>
        ${capCells}
        <td class="free-limits-cell">${formatInlineCode(row.freeLimits)}</td>
        <td class="token-cell">${formatTokens(row.contextWindow)}</td>
        <td class="token-cell">${formatTokens(row.maxOutput)}</td>
        <td class="website-cell">${websiteCell}</td>
      </tr>`;
      })
      .join("");
  }

  function renderGrid() {
    if (!els.grid) return;
    const list = filteredModels();
    renderTable(list);
    const total = state.models.length;
    const hasFilters =
      state.query.trim() !== "" || state.provider !== "" || state.caps.size > 0;

    if (els.resultCount) {
      const uniqueTotal = new Set(state.models.map((m) => m.model_id)).size;
      els.resultCount.textContent =
        total === 0
          ? ""
          : list.length === total
          ? `${total} listings · ${uniqueTotal} unique models`
          : `${list.length} of ${total} listings`;
    }

    if (els.reset) els.reset.hidden = !hasFilters;
    if (els.clearSearch) els.clearSearch.hidden = state.query === "";

    if (els.capFilters) {
      els.capFilters.querySelectorAll(".filter-chip").forEach((btn) => {
        const active = state.caps.has(btn.dataset.cap);
        btn.classList.toggle("is-active", active);
        btn.setAttribute("aria-pressed", String(active));
      });
    }
    if (els.stats) {
      els.stats.querySelectorAll("button.stat-pill[data-cap]").forEach((btn) => {
        btn.setAttribute(
          "aria-pressed",
          String(state.caps.has(btn.dataset.cap))
        );
      });
    }

    if (list.length === 0) {
      els.grid.innerHTML = "";
      els.grid.hidden = true;
      els.grid.setAttribute("aria-busy", "false");
      if (els.empty) {
        els.empty.hidden = false;
        if (total === 0) {
          els.emptyTitle.textContent = "No free models found yet";
          els.emptyText.textContent =
            "No models are listed yet. Please check back soon.";
          els.emptyAction.hidden = true;
        } else {
          els.emptyTitle.textContent = "No models match those filters";
          els.emptyText.textContent =
            "Try a different search term or clear a capability filter.";
          els.emptyAction.hidden = false;
          els.emptyAction.textContent = "Clear filters";
        }
      }
      return;
    }

    if (els.empty) els.empty.hidden = true;
    els.grid.hidden = false;
    els.grid.innerHTML = list.map(cardHtml).join("");
    els.grid.setAttribute("aria-busy", "false");
  }

  function showcaseHtml(model, index) {
    const provider = String(model.provider || "unknown");
    const modelId = String(model.model_id || "");
    const hue = providerHue(provider);
    const icon = modelIcon(modelId);
    const iconHtml = icon
      ? `<img class="model-icon" src="${escapeHtml(icon)}" alt="" width="18" height="18" loading="lazy">`
      : "";
    const caps = CAPS.filter((cap) => model[cap.key])
      .map(
        (cap) =>
          `<span class="showcase-cap" data-cap="${cap.key}" title="${cap.label}">${ICONS[cap.key]}</span>`
      )
      .join("");

    return `
      <a class="showcase-card glass" href="${escapeHtml(modelUrl(model))}" style="--delay:${Math.min(index, 8) * 50}ms; --hue:${hue}">
        <span class="showcase-info">
          <span class="showcase-name" title="${escapeHtml(modelId)}">${iconHtml}<span>${escapeHtml(modelId)}</span></span>
          <span class="showcase-meta"><span class="free-badge">Free</span></span>
        </span>
        <span class="showcase-caps" aria-hidden="true">${caps}</span>
        <span class="showcase-arrow" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M5 12h14"/><path d="M13 6l6 6-6 6"/></svg></span>
      </a>`;
  }

  function renderShowcase() {
    if (!els.showcaseGrid) return;
    const featured = [...state.models]
      .sort(
        (a, b) =>
          capCount(b) - capCount(a) ||
          String(a.provider || "").localeCompare(String(b.provider || "")) ||
          String(a.model_id || "").localeCompare(String(b.model_id || ""))
      )
      .slice(0, 6);

    if (featured.length === 0) {
      els.showcaseGrid.innerHTML = "";
      if (els.showcaseEmpty) {
        els.showcaseEmpty.textContent =
          "No free models are listed yet. Please check back soon.";
        els.showcaseEmpty.hidden = false;
      }
      return;
    }
    if (els.showcaseEmpty) {
      els.showcaseEmpty.hidden = true;
      els.showcaseEmpty.textContent = "";
    }
    els.showcaseGrid.innerHTML = featured.map(showcaseHtml).join("");
  }

  /* ---------- filters ---------- */

  function toggleCap(key) {
    if (!key || !els.grid) return;
    if (state.view !== "directory" && state.setView) {
      state.setView("directory", true);
    }
    if (state.caps.has(key)) state.caps.delete(key);
    else state.caps.add(key);
    renderGrid();
  }

  function resetFilters() {
    state.query = "";
    state.provider = "";
    state.caps.clear();
    state.sort = "provider";
    if (els.search) els.search.value = "";
    if (els.provider) els.provider.value = "";
    if (els.sort) els.sort.value = "provider";
    renderGrid();
  }

  function applyQueryParam() {
    if (!els.search) return;
    try {
      const q = new URLSearchParams(window.location.search).get("q");
      if (q) {
        state.query = q;
        els.search.value = q;
      }
    } catch {
      /* ignore malformed query strings */
    }
  }

  function bindEvents() {
    if (els.search) {
      els.search.addEventListener("input", () => {
        state.query = els.search.value;
        renderGrid();
      });
    }

    if (els.clearSearch) {
      els.clearSearch.addEventListener("click", () => {
        state.query = "";
        els.search.value = "";
        els.search.focus();
        renderGrid();
      });
    }

    if (els.provider) {
      els.provider.addEventListener("change", () => {
        state.provider = els.provider.value;
        renderGrid();
      });
    }

    if (els.sort) {
      els.sort.addEventListener("change", () => {
        state.sort = els.sort.value;
        renderGrid();
      });
    }

    if (els.capFilters) {
      els.capFilters.addEventListener("click", (event) => {
        const btn = event.target.closest(".filter-chip");
        if (btn) toggleCap(btn.dataset.cap);
      });
    }

    if (els.stats && els.grid) {
      els.stats.addEventListener("click", (event) => {
        const btn = event.target.closest("button.stat-pill[data-cap]");
        if (btn) toggleCap(btn.dataset.cap);
      });
    }

    if (els.reset) els.reset.addEventListener("click", resetFilters);

    if (els.emptyAction) {
      els.emptyAction.addEventListener("click", () => {
        if (state.loaded) resetFilters();
        else loadData();
      });
    }

    if (els.grid) {
      els.grid.addEventListener("click", async (event) => {
        const btn = event.target.closest("button.copy-btn");
        if (!btn) return;
        const modelId = btn.dataset.model || "";
        const ok = await copyText(modelId);
        if (!ok) {
          showToast("Could not copy — select the model ID manually");
          return;
        }
        const label = btn.querySelector("span");
        btn.classList.add("is-copied");
        if (label) label.textContent = "Copied!";
        window.setTimeout(() => {
          btn.classList.remove("is-copied");
          if (label) label.textContent = "Copy model ID";
        }, 1500);
        showToast(`Copied ${modelId}`);
      });
    }
  }

  /* ---------- ads ---------- */

  function adsEnabled() {
    const ads = CONFIG.adsense || {};
    return Boolean(
      ads.enabled && /^ca-pub-\d{16}$/.test(String(ads.client || ""))
    );
  }

  function initAds() {
    if (!adsEnabled()) return;
    const ads = CONFIG.adsense;

    const meta = document.createElement("meta");
    meta.name = "google-adsense-account";
    meta.content = ads.client;
    document.head.appendChild(meta);

    // The loader tag is already in the static <head>; only inject it if absent.
    if (!document.querySelector('script[src*="adsbygoogle.js"]')) {
      const script = document.createElement("script");
      script.async = true;
      script.src =
        "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=" +
        encodeURIComponent(ads.client);
      script.crossOrigin = "anonymous";
      document.head.appendChild(script);
    }

    document.querySelectorAll("[data-ad-region]").forEach((region) => {
      if (region.querySelector(".adsbygoogle")) return;
      const key = region.getAttribute("data-ad-region");
      const slot = String((ads.slots && ads.slots[key]) || "");
      if (!slot || /^0+$/.test(slot)) return;
      region.innerHTML = `
        <div class="ad-shell glass">
          <span class="ad-label">Advertisement</span>
          <ins class="adsbygoogle"
               style="display:block"
               data-ad-client="${escapeHtml(ads.client)}"
               data-ad-slot="${escapeHtml(slot)}"
               data-ad-format="auto"
               data-full-width-responsive="true"></ins>
        </div>`;
      region.removeAttribute("aria-hidden");
      (window.adsbygoogle = window.adsbygoogle || []).push({});
    });
  }

  /* ---------- view switch (Directory / Index / Table) ---------- */

  function initViewSwitch() {
    const tabs = document.querySelectorAll("[data-view-tab]");
    if (!tabs.length) return;
    const directory = $("models");
    const index = $("all-models");
    const table = $("models-table-section");

    function setView(view, updateUrl) {
      const next =
        view === "index" || view === "table" ? view : "directory";
      state.view = next;
      tabs.forEach((tab) => {
        const active = tab.getAttribute("data-view-tab") === state.view;
        tab.classList.toggle("is-active", active);
        tab.setAttribute("aria-pressed", String(active));
      });
      if (directory) directory.hidden = next !== "directory";
      if (index) index.hidden = next !== "index";
      if (table) table.hidden = next !== "table";
      if (next === "table") renderTable();
      if (updateUrl) {
        try {
          const url = new URL(window.location.href);
          if (next === "index" || next === "table") {
            url.searchParams.set("view", next);
          } else {
            url.searchParams.delete("view");
          }
          url.hash = "";
          window.history.replaceState(
            null,
            "",
            url.pathname + (url.search || "")
          );
        } catch {
          /* ignore */
        }
      }
    }

    state.setView = setView;
    tabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        setView(tab.getAttribute("data-view-tab") || "directory", true);
      });
    });

    let initial = "directory";
    try {
      const params = new URLSearchParams(window.location.search);
      if (params.get("view") === "index") initial = "index";
      if (params.get("view") === "table") initial = "table";
      if (
        window.location.hash === "#all-models" ||
        window.location.hash === "#index"
      ) {
        initial = "index";
      }
      if (
        window.location.hash === "#table" ||
        window.location.hash === "#models-table-section"
      ) {
        initial = "table";
      }
    } catch {
      /* ignore */
    }
    setView(initial, false);
  }

  /* ---------- links / load ---------- */

  function initLinks() {
    if (els.year) els.year.textContent = String(new Date().getFullYear());
    const url = String(CONFIG.githubUrl || "").trim();
    if (!url) return;
    ["github-link", "github-link-footer"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) {
        el.href = url;
        el.hidden = false;
      }
    });
  }

  function applyData(data, providers, modelIcons, providerIcons) {
    state.models = Array.isArray(data.models) ? data.models : [];
    state.generatedAt = data.generated_at || null;
    state.totalFetched = Number(data.total_fetched) || state.models.length;
    if (providers && typeof providers === "object") {
      state.providers = providers.providers || providers;
    }
    if (modelIcons && typeof modelIcons === "object") {
      state.modelIcons = modelIcons;
    }
    if (providerIcons && typeof providerIcons === "object") {
      state.providerIcons = providerIcons;
    }
    state.loaded = true;
    renderProviderOptions();
    renderStats();
    renderMeta();
    renderGrid();
    renderTable();
    renderShowcase();
  }

  function showLoadError(error) {
    state.loaded = false;
    if (els.grid) {
      els.grid.hidden = true;
      els.grid.innerHTML = "";
      els.grid.setAttribute("aria-busy", "false");
    }
    if (els.resultCount) els.resultCount.textContent = "";
    if (els.empty) {
      els.empty.hidden = false;
      if (els.emptyTitle) {
        els.emptyTitle.textContent = "Could not load the model directory";
      }
      if (els.emptyText) {
        els.emptyText.textContent =
          "The model list could not be loaded. Please refresh the page and try again.";
      }
      if (els.emptyAction) {
        els.emptyAction.hidden = false;
        els.emptyAction.textContent = "Try again";
      }
    }
    if (els.updatedAt) {
      els.updatedAt.textContent = els.grid
        ? "Directory unavailable — retry below"
        : "Directory unavailable — please refresh the page";
    }
    if (els.showcaseGrid) els.showcaseGrid.innerHTML = "";
    if (els.showcaseEmpty) {
      els.showcaseEmpty.hidden = false;
      els.showcaseEmpty.textContent =
        "The model list could not be loaded. Please refresh the page.";
    }
    console.error("Failed to load model data:", error);
  }

  async function loadProviders() {
    try {
      const response = await fetch("data/providers.json", {
        cache: "no-store",
      });
      if (!response.ok) return {};
      const data = await response.json();
      return data && typeof data === "object" ? data : {};
    } catch {
      return {};
    }
  }

  async function loadModelIcons() {
    try {
      const response = await fetch("data/model_icons.json", {
        cache: "no-store",
      });
      if (!response.ok) return {};
      const data = await response.json();
      return data && typeof data === "object" ? data : {};
    } catch {
      return {};
    }
  }

  async function loadProviderIcons() {
    try {
      const response = await fetch("data/provider_icons.json", {
        cache: "no-store",
      });
      if (!response.ok) return {};
      const data = await response.json();
      return data && typeof data === "object" ? data : {};
    } catch {
      return {};
    }
  }

  async function loadData() {
    if (els.grid) els.grid.setAttribute("aria-busy", "true");
    if (els.empty) els.empty.hidden = true;

    const embedded = window.MODELS_DATA;
    const hasEmbedded = Boolean(embedded && typeof embedded === "object");

    // When opened straight from disk, fetch() is blocked; use the embedded copy.
    if (location.protocol === "file:" && hasEmbedded) {
      applyData(embedded);
      return;
    }

    try {
      const [response, providers, modelIcons, providerIcons] =
        await Promise.all([
          fetch("data/models.json", { cache: "no-store" }),
          loadProviders(),
          loadModelIcons(),
          loadProviderIcons(),
        ]);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      applyData(await response.json(), providers, modelIcons, providerIcons);
    } catch (error) {
      if (hasEmbedded) {
        applyData(embedded);
        return;
      }
      showLoadError(error);
    }
  }

  function init() {
    renderCapFilters();
    renderLegendIcons();
    initLinks();
    applyQueryParam();
    bindEvents();
    initViewSwitch();
    initAds();
    loadData();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
