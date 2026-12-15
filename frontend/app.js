/**
 * Composio OAuth Compass — Frontend Application (Block 5: Library & Core Renderer)
 */
(function () {
  "use strict";

  const API_BASE = typeof window.COMPASS_API_BASE === "string" ? window.COMPASS_API_BASE : "";
  const REDIRECT_URI = "https://backend.composio.dev/api/v1/auth-apps/add";

  const state = {
    activeTab: "library",
    guides: [],
    filteredGuides: [],
    selectedGuideId: null,
    difficulty: "All",
    searchQuery: "",
    chartInstance: null,
  };

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function readChecklistStorage(guideId) {
    try {
      const raw = window.localStorage.getItem("composio_compass_checklist_" + guideId);
      if (!raw) return {};
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch (_err) {
      return {};
    }
  }

  function writeChecklistStorage(guideId, map) {
    try {
      window.localStorage.setItem("composio_compass_checklist_" + guideId, JSON.stringify(map));
    } catch (_err) {
      // Ignore storage quota / privacy mode errors safely
    }
  }

  function showBanner(message, isError) {
    const banner = document.getElementById("global-banner");
    const textEl = document.getElementById("global-banner-text");
    if (!banner || !textEl) return;
    textEl.textContent = message;
    banner.classList.remove("hidden", "border-rose-200", "bg-rose-50", "text-rose-800", "border-emerald-200", "bg-emerald-50", "text-emerald-800");
    if (isError) {
      banner.classList.add("border-rose-200", "bg-rose-50", "text-rose-800");
    } else {
      banner.classList.add("border-emerald-200", "bg-emerald-50", "text-emerald-800");
    }
  }

  function hideBanner() {
    const banner = document.getElementById("global-banner");
    if (banner) banner.classList.add("hidden");
  }

  async function copyText(text, triggerBtn) {
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      if (triggerBtn) {
        const orig = triggerBtn.textContent;
        triggerBtn.textContent = "Copied!";
        setTimeout(() => {
          triggerBtn.textContent = orig;
        }, 1400);
      }
    } catch (_err) {
      showBanner("Clipboard copy was blocked by browser permissions.", true);
    }
  }

  function difficultyBadgeClasses(difficulty) {
    if (difficulty === "Unrated") return "bg-slate-100 text-slate-600 border-slate-300";
    if (difficulty === "Easy") return "bg-emerald-50 text-emerald-700 border-emerald-200";
    if (difficulty === "Medium") return "bg-amber-50 text-amber-700 border-amber-200";
    return "bg-rose-50 text-rose-700 border-rose-200";
  }

  function guideToMarkdown(guide) {
    const lines = [
      `# ${guide.name} — OAuth 2.0 Setup & Approval Guide`,
      "",
      `- **Category:** ${guide.category}`,
      `- **Difficulty:** ${guide.difficulty}`,
      `- **Setup Effort:** ${guide.setup_time} (${guide.setup_hours}h)`,
      `- **Approval Wait:** ${guide.approval_wait} (max ~${guide.approval_days} days)`,
      `- **Composio Managed Auth:** ${guide.managed_auth_status}`,
      `- **Standard Redirect URI:** \`${REDIRECT_URI}\``,
      `- **Hands-On Console Tested:** ${guide.tested_live ? "Yes" : "No (Docs Verified / Needs Console Test)"}`,
      "",
      "## Composio Managed vs. BYO Decision",
      guide.composio_decision,
      "",
      "## Critical 2026 Nuances & Blockers",
      guide.gotcha_2026,
      "",
      "## Agent vs. Human Handoff",
      "### What an AI Agent Can Automate",
      ...guide.agent_can_do.map((item) => `- ${item}`),
      "",
      "### What the Human Developer Must Do",
      ...guide.human_must_do.map((item) => `- ${item}`),
      "",
      "## Step-by-Step Setup Checklist",
      ...guide.steps.map((step, i) => `${i + 1}. [ ] ${step}`),
      "",
      "## Verified Facts",
      ...guide.verified_facts.map((item) => `- ${item}`),
      "",
      "## Uncertainties & Live Verification Items",
      ...(guide.uncertainties.length ? guide.uncertainties.map((item) => `- ${item}`) : ["- None"]),
      "",
      "## Official Documentation Sources",
      ...guide.sources.map((src) => `- [${src.title}](${src.url})`),
    ];

    if (Array.isArray(guide.templates) && guide.templates.length > 0) {
      lines.push("", "## Ready-to-Use Blocker Templates");
      guide.templates.forEach((tpl) => {
        lines.push("", `### ${tpl.title}`, "```" + tpl.format, tpl.content, "```");
      });
    }
    return lines.join("\n") + "\n";
  }

  function downloadGuideMarkdown(guide) {
    const md = guideToMarkdown(guide);
    const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${guide.id}-oauth-guide.md`;
    document.body.appendChild(anchor);
    anchor.click();
    document.body.removeChild(anchor);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function renderGuideDetailHtml(guide) {
    const checklistState = readChecklistStorage(guide.id);
    const totalSteps = guide.steps.length;
    const completedCount = guide.steps.filter((_, idx) => Boolean(checklistState[String(idx)])).length;
    const pct = totalSteps > 0 ? Math.round((completedCount / totalSteps) * 100) : 0;

    const badgeCls = difficultyBadgeClasses(guide.difficulty);
    const testedBadge = guide.tested_live
      ? '<span class="text-[11px] font-mono px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-200">Hands-On Console Tested</span>'
      : '<span class="text-[11px] font-mono px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700 border border-slate-200">Docs Verified · Console Test Pending</span>';

    const uncertaintiesHtml = guide.uncertainties.length
      ? guide.uncertainties
          .map(
            (item) =>
              `<li class="text-xs sm:text-sm text-amber-900 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">${escapeHtml(item)}</li>`
          )
          .join("")
      : '<li class="text-xs sm:text-sm text-slate-500">All baseline items backed by official Dec 2026 documentation.</li>';

    return `
      <div class="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden" data-guide-root="${escapeHtml(guide.id)}">
        <!-- Header -->
        <div class="p-5 sm:p-6 border-b border-slate-200 bg-slate-50/70">
          <div class="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
            <div class="space-y-1.5">
              <div class="flex items-center gap-2 flex-wrap">
                <h2 class="text-xl font-bold text-slate-900">${escapeHtml(guide.name)}</h2>
                <span class="text-xs font-semibold px-2.5 py-0.5 rounded-full border ${badgeCls}">${escapeHtml(guide.difficulty)}</span>
                ${testedBadge}
              </div>
              <p class="text-xs font-mono text-slate-500">${escapeHtml(guide.category)} · slug: ${escapeHtml(guide.id)}</p>
            </div>
            <div class="flex items-center gap-2 flex-wrap">
              <button type="button" data-action="copy-redirect" class="px-3 py-1.5 rounded-lg text-xs font-medium bg-white border border-slate-300 text-slate-700 hover:bg-slate-100">
                Copy Redirect URI
              </button>
              <button type="button" data-action="copy-markdown" data-guide-id="${escapeHtml(guide.id)}" class="px-3 py-1.5 rounded-lg text-xs font-medium bg-white border border-slate-300 text-slate-700 hover:bg-slate-100">
                Copy Markdown
              </button>
              <button type="button" data-action="download-markdown" data-guide-id="${escapeHtml(guide.id)}" class="px-3 py-1.5 rounded-lg text-xs font-medium bg-indigo-600 text-white hover:bg-indigo-700">
                Download .md
              </button>
            </div>
          </div>

          <!-- Setup vs Approval Cards -->
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 mt-4">
            <div class="bg-white rounded-lg border border-slate-200 p-3.5">
              <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Hands-On Setup Effort</p>
              <p class="mt-1 text-base font-bold text-slate-900">${escapeHtml(guide.setup_time)}</p>
              <p class="text-xs text-slate-500">${escapeHtml(guide.setup_hours)} hours estimated engineering time</p>
            </div>
            <div class="bg-white rounded-lg border border-slate-200 p-3.5">
              <p class="text-[11px] font-semibold uppercase tracking-wider text-slate-500">External Approval Wait</p>
              <p class="mt-1 text-base font-bold text-slate-900">${escapeHtml(guide.approval_wait)}</p>
              <p class="text-xs text-slate-500">Up to ${escapeHtml(guide.approval_days)} calendar days for review</p>
            </div>
          </div>
        </div>

        <div class="p-5 sm:p-6 space-y-6">
          <!-- Composio Managed vs BYO Decision -->
          <div class="rounded-xl border border-indigo-200 bg-indigo-50/70 p-4">
            <div class="flex items-center justify-between gap-2 flex-wrap mb-1.5">
              <h3 class="text-xs font-semibold uppercase tracking-wider text-indigo-900">Composio Managed vs. BYO Decision</h3>
              <span class="text-[11px] font-mono px-2 py-0.5 rounded bg-white text-indigo-800 border border-indigo-200">${escapeHtml(guide.managed_auth_status)}</span>
            </div>
            <p class="text-sm text-indigo-950 leading-relaxed">${escapeHtml(guide.composio_decision)}</p>
          </div>

          <!-- Critical 2026 Nuances -->
          <div class="rounded-xl border border-rose-200 bg-rose-50/60 p-4">
            <h3 class="text-xs font-semibold uppercase tracking-wider text-rose-900 mb-1.5">Critical 2026 Nuances &amp; Blockers</h3>
            <p class="text-sm text-rose-950 leading-relaxed">${escapeHtml(guide.gotcha_2026)}</p>
          </div>

          <!-- Agent vs Human Two-Column Split -->
          <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div class="rounded-xl border border-emerald-200 bg-emerald-50/40 p-4">
              <h3 class="text-xs font-semibold uppercase tracking-wider text-emerald-900 mb-2.5">Agent Can Automate</h3>
              <ul class="space-y-2 text-xs sm:text-sm text-slate-800 list-disc pl-4">
                ${guide.agent_can_do.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}
              </ul>
            </div>
            <div class="rounded-xl border border-amber-200 bg-amber-50/40 p-4">
              <h3 class="text-xs font-semibold uppercase tracking-wider text-amber-900 mb-2.5">Human Developer Must Handle</h3>
              <ul class="space-y-2 text-xs sm:text-sm text-slate-800 list-disc pl-4">
                ${guide.human_must_do.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}
              </ul>
            </div>
          </div>

          <!-- Persistent Interactive Checklist -->
          <div class="rounded-xl border border-slate-200 p-4">
            <div class="flex items-center justify-between gap-2 mb-2">
              <h3 class="text-sm font-semibold text-slate-900">Setup Checklist</h3>
              <span class="text-xs font-mono text-slate-600" id="checklist-progress-label-${escapeHtml(guide.id)}">${completedCount}/${totalSteps} completed (${pct}%)</span>
            </div>
            <div class="w-full bg-slate-100 rounded-full h-2 mb-4 overflow-hidden">
              <div id="checklist-progress-bar-${escapeHtml(guide.id)}" class="bg-indigo-600 h-2 rounded-full transition-all" style="width: ${pct}%"></div>
            </div>
            <div class="space-y-2.5">
              ${guide.steps
                .map((step, idx) => {
                  const checked = Boolean(checklistState[String(idx)]);
                  return `
                    <label class="flex items-start gap-3 p-2.5 rounded-lg border border-slate-200 hover:bg-slate-50 cursor-pointer">
                      <input
                        type="checkbox"
                        class="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                        data-checklist-guide="${escapeHtml(guide.id)}"
                        data-checklist-index="${idx}"
                        ${checked ? "checked" : ""}
                      />
                      <span class="text-xs sm:text-sm text-slate-800 ${checked ? "line-through text-slate-400" : ""}">${escapeHtml(step)}</span>
                    </label>
                  `;
                })
                .join("")}
            </div>
          </div>

          <!-- Placeholder slot for Block 6 Blocker Templates -->
          <div data-templates-slot="${escapeHtml(guide.id)}"></div>

          <!-- Evidence Audit: Verified Facts vs Uncertainties -->
          <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div class="rounded-xl border border-slate-200 p-4">
              <h3 class="text-xs font-semibold uppercase tracking-wider text-slate-700 mb-2">Verified Facts (Dec 2026)</h3>
              <ul class="space-y-1.5 text-xs sm:text-sm text-slate-700 list-disc pl-4">
                ${guide.verified_facts.map((f) => `<li>${escapeHtml(f)}</li>`).join("")}
              </ul>
            </div>
            <div class="rounded-xl border border-slate-200 p-4">
              <h3 class="text-xs font-semibold uppercase tracking-wider text-slate-700 mb-2">Needs Live Verification</h3>
              <ul class="space-y-2">
                ${uncertaintiesHtml}
              </ul>
            </div>
          </div>

          <!-- Official Sources -->
          <div class="border-t border-slate-200 pt-4">
            <h3 class="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">Official Documentation Sources</h3>
            <div class="flex flex-wrap gap-2">
              ${guide.sources
                .map(
                  (src) =>
                    `<a href="${escapeHtml(src.url)}" target="_blank" rel="noopener noreferrer" class="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-800 border border-slate-200">${escapeHtml(src.title)} &nearr;</a>`
                )
                .join("")}
            </div>
          </div>
        </div>
      </div>
    `;
  }

  function renderGuideList() {
    const listEl = document.getElementById("guide-list");
    if (!listEl) return;

    if (state.filteredGuides.length === 0) {
      listEl.innerHTML = `
        <div class="bg-white rounded-xl border border-slate-200 p-6 text-center text-sm text-slate-500">
          No providers match your current search or difficulty filter.
        </div>
      `;
      return;
    }

    listEl.innerHTML = state.filteredGuides
      .map((guide) => {
        const isSelected = guide.id === state.selectedGuideId;
        const badgeCls = difficultyBadgeClasses(guide.difficulty);
        return `
          <button
            type="button"
            data-select-guide="${escapeHtml(guide.id)}"
            class="w-full text-left rounded-xl border p-4 transition shadow-sm ${
              isSelected
                ? "bg-indigo-50/80 border-indigo-500 ring-2 ring-indigo-500/20"
                : "bg-white border-slate-200 hover:border-slate-300 hover:bg-slate-50"
            }"
          >
            <div class="flex items-center justify-between gap-2">
              <span class="font-semibold text-sm text-slate-900">${escapeHtml(guide.name)}</span>
              <span class="text-[11px] font-semibold px-2 py-0.5 rounded-full border ${badgeCls}">${escapeHtml(guide.difficulty)}</span>
            </div>
            <p class="mt-1 text-xs text-slate-500">${escapeHtml(guide.category)}</p>
            <div class="mt-3 grid grid-cols-2 gap-2 text-[11px] font-mono">
              <div class="bg-slate-100 rounded px-2 py-1 text-slate-700 truncate">Setup: ${escapeHtml(guide.setup_time)}</div>
              <div class="bg-slate-100 rounded px-2 py-1 text-slate-700 truncate">Wait: ${escapeHtml(guide.approval_days)}d max</div>
            </div>
          </button>
        `;
      })
      .join("");
  }

  function renderSelectedGuide() {
    const detailEl = document.getElementById("library-detail");
    if (!detailEl) return;
    const guide =
      state.filteredGuides.find((g) => g.id === state.selectedGuideId) ||
      state.guides.find((g) => g.id === state.selectedGuideId) ||
      state.filteredGuides[0];

    if (!guide) {
      detailEl.innerHTML = `
        <div class="bg-white rounded-xl border border-slate-200 p-8 text-center text-sm text-slate-500">
          Select a provider to inspect its OAuth guide.
        </div>
      `;
      return;
    }

    state.selectedGuideId = guide.id;
    detailEl.innerHTML = renderGuideDetailHtml(guide);
    if (typeof window.CompassHooks?.onGuideRendered === "function") {
      window.CompassHooks.onGuideRendered(guide, detailEl);
    }
  }

  function applyFilters() {
    const q = state.searchQuery.trim().toLowerCase();
    state.filteredGuides = state.guides.filter((g) => {
      const diffOk = state.difficulty === "All" || g.difficulty === state.difficulty;
      if (!diffOk) return false;
      if (!q) return true;
      const haystack = [g.name, g.category, g.gotcha_2026, g.composio_decision, g.approval_wait]
        .join(" ")
        .toLowerCase();
      return haystack.includes(q);
    });

    if (!state.filteredGuides.some((g) => g.id === state.selectedGuideId)) {
      state.selectedGuideId = state.filteredGuides.length ? state.filteredGuides[0].id : null;
    }

    renderGuideList();
    renderSelectedGuide();
  }

  function renderFrictionChart() {
    const canvas = document.getElementById("friction-chart");
    if (!canvas || typeof window.Chart !== "function" || state.guides.length === 0) return;

    if (state.chartInstance) {
      state.chartInstance.destroy();
    }

    const labels = state.guides.map((g) => g.name);
    const setupHours = state.guides.map((g) => g.setup_hours);
    const approvalDays = state.guides.map((g) => g.approval_days);

    state.chartInstance = new window.Chart(canvas.getContext("2d"), {
      type: "bar",
      data: {
        labels,
        datasets: [
          {
            label: "Setup Effort (Hours)",
            data: setupHours,
            backgroundColor: "rgba(79, 70, 229, 0.85)",
            borderRadius: 6,
            yAxisID: "yHours",
          },
          {
            label: "Approval Wait (Max Days)",
            data: approvalDays,
            backgroundColor: "rgba(244, 63, 94, 0.8)",
            borderRadius: 6,
            yAxisID: "yDays",
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        scales: {
          yHours: {
            type: "linear",
            position: "left",
            beginAtZero: true,
            title: { display: true, text: "Setup Hours" },
          },
          yDays: {
            type: "linear",
            position: "right",
            beginAtZero: true,
            grid: { drawOnChartArea: false },
            title: { display: true, text: "Approval Wait (Days)" },
          },
        },
      },
    });
  }

  function switchTab(tabName) {
    state.activeTab = tabName;
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      panel.classList.toggle("hidden", panel.id !== "tab-" + tabName);
    });
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      const isActive = btn.getAttribute("data-tab") === tabName;
      btn.classList.toggle("bg-indigo-600", isActive);
      btn.classList.toggle("text-white", isActive);
      btn.classList.toggle("text-slate-300", !isActive);
    });
  }

  async function loadGuides() {
    try {
      const resp = await fetch(`${API_BASE}/api/guides`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      state.guides = Array.isArray(data) ? data : [];
      if (state.guides.length > 0 && !state.selectedGuideId) {
        state.selectedGuideId = state.guides[0].id;
      }
      renderFrictionChart();
      applyFilters();
    } catch (err) {
      showBanner(`Failed to load verified guides (${err.message}).`, true);
    }
  }

  async function checkHealth() {
    const pill = document.getElementById("health-pill");
    if (!pill) return;
    try {
      const resp = await fetch(`${API_BASE}/api/health`);
      if (!resp.ok) throw new Error("Health check failed");
      const body = await resp.json();
      const modeText = body.live_llm_enabled ? "Live LLM Active" : "Fallback Ready";
      pill.innerHTML = `<span class="w-2 h-2 rounded-full bg-emerald-400"></span><span>${body.verified_count} Guides · ${escapeHtml(modeText)}</span>`;
    } catch (_err) {
      pill.innerHTML = '<span class="w-2 h-2 rounded-full bg-rose-400"></span><span>API Offline</span>';
    }
  }

  function findGuideById(guideId) {
    const fromLibrary = state.guides.find((g) => g.id === guideId);
    if (fromLibrary) return fromLibrary;
    if (window.CompassHooks?.getLiveGuide) {
      const liveGuide = window.CompassHooks.getLiveGuide();
      if (liveGuide && liveGuide.id === guideId) return liveGuide;
    }
    return null;
  }

  function bindEvents() {
    document.addEventListener("click", (event) => {
      const tabBtn = event.target.closest("[data-tab]");
      if (tabBtn) {
        switchTab(tabBtn.getAttribute("data-tab"));
        return;
      }

      const filterBtn = event.target.closest("[data-difficulty]");
      if (filterBtn) {
        state.difficulty = filterBtn.getAttribute("data-difficulty") || "All";
        document.querySelectorAll(".filter-pill").forEach((pill) => {
          const active = pill.getAttribute("data-difficulty") === state.difficulty;
          pill.classList.toggle("bg-slate-900", active);
          pill.classList.toggle("text-white", active);
          pill.classList.toggle("border-slate-900", active);
          pill.classList.toggle("bg-white", !active);
          pill.classList.toggle("text-slate-700", !active);
          pill.classList.toggle("border-slate-300", !active);
        });
        applyFilters();
        return;
      }

      const selectBtn = event.target.closest("[data-select-guide]");
      if (selectBtn) {
        state.selectedGuideId = selectBtn.getAttribute("data-select-guide");
        renderGuideList();
        renderSelectedGuide();
        return;
      }

      const copyUriBtn = event.target.closest("[data-copy-uri], [data-action='copy-redirect']");
      if (copyUriBtn) {
        copyText(REDIRECT_URI, copyUriBtn);
        return;
      }

      const copyMdBtn = event.target.closest("[data-action='copy-markdown']");
      if (copyMdBtn) {
        const g = findGuideById(copyMdBtn.getAttribute("data-guide-id"));
        if (g) copyText(guideToMarkdown(g), copyMdBtn);
        return;
      }

      const downloadMdBtn = event.target.closest("[data-action='download-markdown']");
      if (downloadMdBtn) {
        const g = findGuideById(downloadMdBtn.getAttribute("data-guide-id"));
        if (g) downloadGuideMarkdown(g);
        return;
      }

      if (event.target.id === "dismiss-banner-btn") {
        hideBanner();
      }
    });

    const searchInput = document.getElementById("library-search");
    if (searchInput) {
      searchInput.addEventListener("input", (event) => {
        state.searchQuery = event.target.value || "";
        applyFilters();
      });
    }

    document.addEventListener("change", (event) => {
      const checkbox = event.target.closest("[data-checklist-guide]");
      if (!checkbox) return;
      const guideId = checkbox.getAttribute("data-checklist-guide");
      const index = checkbox.getAttribute("data-checklist-index");
      const map = readChecklistStorage(guideId);
      map[String(index)] = checkbox.checked;
      writeChecklistStorage(guideId, map);

      const labelSpan = checkbox.parentElement?.querySelector("span");
      if (labelSpan) {
        labelSpan.classList.toggle("line-through", checkbox.checked);
        labelSpan.classList.toggle("text-slate-400", checkbox.checked);
      }

      const guide = findGuideById(guideId);
      if (guide) {
        const total = guide.steps.length;
        const done = guide.steps.filter((_, i) => Boolean(map[String(i)])).length;
        const pct = total > 0 ? Math.round((done / total) * 100) : 0;
        const label = document.getElementById(`checklist-progress-label-${guideId}`);
        const bar = document.getElementById(`checklist-progress-bar-${guideId}`);
        if (label) label.textContent = `${done}/${total} completed (${pct}%)`;
        if (bar) bar.style.width = `${pct}%`;
      }
    });
  }

  // Expose minimal shared helpers so Block 6 can extend cleanly without duplication
  window.CompassCore = {
    API_BASE,
    escapeHtml,
    copyText,
    showBanner,
    hideBanner,
    renderGuideDetailHtml,
    switchTab,
    getGuides: () => state.guides,
  };

  /**
   * Block 6 Extension: Blocker Templates Accordion & Live Agent Investigator
   */
  const liveState = {
    currentGuide: null,
    isLoading: false,
  };

  function renderBlockerTemplates(guide, rootEl) {
    if (!rootEl || !Array.isArray(guide.templates) || guide.templates.length === 0) return;
    const slot = rootEl.querySelector(`[data-templates-slot="${guide.id}"]`);
    if (!slot) return;

    const itemsHtml = guide.templates
      .map((tpl, idx) => {
        const formatLabel = String(tpl.format || "text").toUpperCase();
        return `
          <details class="group rounded-xl border border-slate-200 bg-slate-50 overflow-hidden" open>
            <summary class="flex items-center justify-between gap-3 px-4 py-3 cursor-pointer select-none bg-white hover:bg-slate-50 border-b border-slate-200">
              <div class="flex items-center gap-2 min-w-0">
                <span class="text-xs sm:text-sm font-semibold text-slate-900 truncate">${escapeHtml(tpl.title)}</span>
                <span class="text-[10px] font-mono font-semibold px-2 py-0.5 rounded bg-indigo-50 text-indigo-700 border border-indigo-200 shrink-0">${escapeHtml(formatLabel)}</span>
              </div>
              <button
                type="button"
                data-action="copy-template"
                data-guide-id="${escapeHtml(guide.id)}"
                data-template-index="${idx}"
                class="px-2.5 py-1 rounded-md text-xs font-semibold bg-indigo-600 text-white hover:bg-indigo-700 shrink-0"
              >
                Copy Template
              </button>
            </summary>
            <pre class="p-4 text-xs font-mono text-slate-100 bg-slate-950 overflow-x-auto leading-relaxed"><code>${escapeHtml(tpl.content)}</code></pre>
          </details>
        `;
      })
      .join("");

    slot.innerHTML = `
      <div class="space-y-3" data-blocker-templates="true">
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-sm font-semibold text-slate-900">Ready-to-Use Blocker Templates</h3>
          <span class="text-xs font-mono text-slate-500">${guide.templates.length} template(s)</span>
        </div>
        <div class="space-y-3">${itemsHtml}</div>
      </div>
    `;
  }

  function highlightVerificationTags(rootEl) {
    if (!rootEl) return;
    rootEl.querySelectorAll("p, li").forEach((node) => {
      if (node.textContent && node.textContent.includes("[Needs Live Verification]")) {
        node.classList.add("ring-1", "ring-amber-300", "bg-amber-50/70", "rounded", "px-2", "py-1");
      }
    });
  }

  window.CompassHooks = {
    onGuideRendered(guide, rootEl) {
      renderBlockerTemplates(guide, rootEl);
      highlightVerificationTags(rootEl);
    },
    getLiveGuide() {
      return liveState.currentGuide;
    },
  };

  function setInvestigatorLoading(loading) {
    liveState.isLoading = loading;
    const submitBtn = document.getElementById("investigate-submit-btn");
    const spinner = document.getElementById("investigate-spinner");
    const btnLabel = document.getElementById("investigate-btn-label");
    const traceStatus = document.getElementById("trace-status");
    if (submitBtn) submitBtn.disabled = loading;
    if (spinner) spinner.classList.toggle("hidden", !loading);
    if (btnLabel) btnLabel.textContent = loading ? "Investigating..." : "Investigate App";
    if (traceStatus) traceStatus.textContent = loading ? "Running pipeline..." : "Complete";
  }

  function showInvestigatorError(message) {
    const errEl = document.getElementById("investigator-error");
    if (!errEl) return;
    if (!message) {
      errEl.classList.add("hidden");
      errEl.textContent = "";
      return;
    }
    errEl.textContent = message;
    errEl.classList.remove("hidden");
  }

  async function animateTraceLines(traceLines) {
    const container = document.getElementById("investigator-trace-lines");
    if (!container) return;
    container.innerHTML = "";
    for (let i = 0; i < traceLines.length; i++) {
      const line = document.createElement("div");
      line.className = "text-emerald-400";
      line.textContent = `> ${traceLines[i]}`;
      container.appendChild(line);
      await new Promise((resolve) => setTimeout(resolve, 110));
    }
  }

  async function runInvestigation(query, useCase) {
    const trimmed = (query || "").trim();
    if (!trimmed) {
      showInvestigatorError("Please enter an app name or official developer docs URL.");
      return;
    }

    showInvestigatorError("");
    setInvestigatorLoading(true);

    const traceContainer = document.getElementById("investigator-trace-lines");
    const resultContainer = document.getElementById("investigator-result");
    const modeBadge = document.getElementById("investigator-mode-badge");
    if (modeBadge) modeBadge.classList.add("hidden");
    if (resultContainer) resultContainer.innerHTML = "";
    if (traceContainer) {
      traceContainer.innerHTML = `<div class="text-sky-400">&gt; Dispatching POST /api/investigate for "${escapeHtml(trimmed)}" (use_case=${escapeHtml(useCase)})...</div>`;
    }

    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 20000);

    try {
      const resp = await fetch(`${API_BASE}/api/investigate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: trimmed, use_case: useCase }),
        signal: controller.signal,
      });

      if (!resp.ok) {
        const errBody = await resp.json().catch(() => ({}));
        throw new Error(errBody.detail || `Server responded with HTTP ${resp.status}`);
      }

      const payload = await resp.json();
      const trace = Array.isArray(payload.trace) ? payload.trace : [];
      await animateTraceLines(trace);

      if (modeBadge) {
        const isLive = payload.mode === "live";
        modeBadge.textContent = isLive ? "Mode: Live LLM + Docs" : "Mode: Fallback Blueprint";
        modeBadge.className = isLive
          ? "text-xs font-mono px-2.5 py-1 rounded-full border bg-emerald-50 text-emerald-800 border-emerald-200"
          : "text-xs font-mono px-2.5 py-1 rounded-full border bg-amber-50 text-amber-800 border-amber-200";
        modeBadge.classList.remove("hidden");
      }

      if (payload.guide && resultContainer) {
        liveState.currentGuide = payload.guide;
        const asked = payload.requested || trimmed;
        const mismatch =
          payload.guide.name &&
          asked &&
          !payload.guide.name.toLowerCase().includes(String(asked).toLowerCase()) &&
          !String(asked).toLowerCase().includes(payload.guide.name.toLowerCase());
        const banner = `<div class="mb-3 rounded-lg border px-3 py-2 text-xs ${
          mismatch ? "border-rose-300 bg-rose-50 text-rose-800" : "border-slate-200 bg-slate-50 text-slate-600"
        }">Requested: <span class="font-mono">${escapeHtml(asked)}</span> &middot; Guide: <span class="font-mono">${escapeHtml(
          payload.guide.name
        )}</span>${mismatch ? " &middot; these do not match, so treat this guide as suspect" : ""}</div>`;
        resultContainer.innerHTML = banner + renderGuideDetailHtml(payload.guide);
        window.CompassHooks.onGuideRendered(payload.guide, resultContainer);
      }
    } catch (err) {
      const friendly =
        err.name === "AbortError"
          ? "The investigation request timed out after 20 seconds. Please retry or check external network connectivity."
          : `Live investigation failed: ${err.message}`;
      showInvestigatorError(friendly);
      if (traceContainer) {
        traceContainer.innerHTML += `<div class="text-rose-400">&gt; Error: ${escapeHtml(friendly)}</div>`;
      }
      const traceStatus = document.getElementById("trace-status");
      if (traceStatus) traceStatus.textContent = "Error";
    } finally {
      clearTimeout(timeoutId);
      setInvestigatorLoading(false);
    }
  }

  function bindBlock6Events() {
    const form = document.getElementById("investigator-form");
    if (form) {
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        const queryInput = document.getElementById("investigator-query");
        const useCaseSelect = document.getElementById("investigator-use-case");
        runInvestigation(queryInput ? queryInput.value : "", useCaseSelect ? useCaseSelect.value : "b2b");
      });
    }

    document.addEventListener("click", (event) => {
      const chip = event.target.closest("[data-quick-app]");
      if (chip) {
        const appName = chip.getAttribute("data-quick-app") || "";
        const queryInput = document.getElementById("investigator-query");
        const useCaseSelect = document.getElementById("investigator-use-case");
        if (queryInput) queryInput.value = appName;
        runInvestigation(appName, useCaseSelect ? useCaseSelect.value : "b2b");
        return;
      }

      const copyTplBtn = event.target.closest("[data-action='copy-template']");
      if (copyTplBtn) {
        event.preventDefault();
        event.stopPropagation();
        const guideId = copyTplBtn.getAttribute("data-guide-id");
        const idx = Number(copyTplBtn.getAttribute("data-template-index"));
        const guide = findGuideById(guideId);
        if (guide && Array.isArray(guide.templates) && guide.templates[idx]) {
          copyText(guide.templates[idx].content, copyTplBtn);
        }
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    bindBlock6Events();
    checkHealth();
    loadGuides();
  });
})();
