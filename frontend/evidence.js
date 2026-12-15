/*
 * Evidence layer for Composio OAuth Compass.
 *
 * Loaded after app.js. It does three things without touching the original UI
 * logic: replaces the hand-written numbers on the KPI row with numbers the API
 * actually produces, appends an evidence block (requirements, review gates, live
 * probes, quote-level sources) to whichever guide is open, and makes guides
 * shareable by link.
 */
(function () {
  "use strict";

  const state = { guides: [], health: null };

  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };

  const esc = (value) =>
    String(value === null || value === undefined ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  async function load() {
    try {
      const [healthRes, guidesRes] = await Promise.all([
        fetch("/api/health"),
        fetch("/api/guides"),
      ]);
      state.health = await healthRes.json();
      state.guides = await guidesRes.json();
      renderKpis();
      annotateDetail();
    } catch (error) {
      console.warn("evidence layer: could not load API data", error);
    }
  }

  function setCard(index, label, value, sub, href) {
    const cards = document.querySelectorAll("main .grid > div");
    const card = cards[index];
    if (!card) return;
    const labelNode = card.querySelector("p");
    const valueNode = card.querySelectorAll("p")[1];
    const subNode = card.querySelectorAll("p")[2];
    if (labelNode && label) labelNode.textContent = label;
    if (valueNode) valueNode.innerHTML = value;
    if (subNode && sub) {
      subNode.innerHTML = href
        ? `${esc(sub)} <a class="text-indigo-600 hover:underline" target="_blank" rel="noopener noreferrer" href="${esc(href)}">source</a>`
        : esc(sub);
    }
  }

  function renderKpis() {
    const health = state.health || {};
    const guides = state.guides || [];
    const managed = guides.filter((g) => /available/i.test(g.managed_auth_status || "")).length;
    const byo = guides.length - managed;
    const probed = guides.filter((g) => g.evidence_level === "probed").length;
    const toolkitLinks = health.composio_toolkit_links;
    const checked = health.composio_index_checked_at
      ? new Date(health.composio_index_checked_at).toLocaleString()
      : "not checked yet";

    setCard(
      0,
      "Composio toolkit pages indexed",
      toolkitLinks
        ? `${toolkitLinks.toLocaleString()} <span class="text-sm font-normal text-slate-500">pages</span>`
        : `— <span class="text-sm font-normal text-slate-500">count unavailable</span>`,
      `Counted from Composio's toolkit index at ${checked}; this build ships ${guides.length} guides, ${probed} probe-confirmed.`,
      "https://docs.composio.dev/toolkits"
    );
    setCard(
      1,
      "Composio-managed OAuth",
      `${managed} <span class="text-sm font-normal text-slate-500">of ${guides.length}</span>`,
      `${probed} of ${guides.length} guides carry a live OAuth probe; managed status read from each Composio toolkit page.`,
      "https://docs.composio.dev/toolkits/managed-auth"
    );
    setCard(
      2,
      "Your own app needed",
      `${byo} <span class="text-sm font-normal text-slate-500">of ${guides.length}</span>`,
      "These guides cover registering the OAuth app and getting it approved.",
      null
    );

    const chartCaption = Array.from(document.querySelectorAll("span")).find((s) =>
      /Verified Baselines|guide set/i.test(s.textContent || "")
    );
    if (chartCaption) chartCaption.textContent = `${guides.length} guides, built ${new Date().toLocaleDateString()}`;

    const allFilter = document.querySelector('[data-difficulty="All"]');
    if (allFilter) allFilter.textContent = `All (${guides.length})`;
  }

  function guideForDetail() {
    const detail = document.getElementById("library-detail");
    if (!detail) return null;
    const heading = detail.querySelector("h2");
    const name = heading ? heading.textContent.trim() : "";
    if (!name) return null;
    return (
      state.guides.find((g) => g.name === name) ||
      state.guides.find((g) => name.toLowerCase().includes(String(g.name).toLowerCase())) ||
      null
    );
  }

  function section(title, subtitle) {
    const wrap = el("div", "mt-4 rounded-xl border border-slate-200 bg-white p-4");
    const head = el("div", "flex items-baseline justify-between gap-2");
    head.appendChild(el("h3", "text-sm font-semibold text-slate-900", title));
    if (subtitle) head.appendChild(el("span", "text-[11px] font-mono text-slate-500", subtitle));
    wrap.appendChild(head);
    return wrap;
  }

  function quoteBlock(quote, url) {
    const box = el("div", "mt-1.5 border-l-2 border-slate-300 pl-2.5");
    box.appendChild(el("p", "text-xs italic text-slate-600", `“${quote}”`));
    if (url) {
      const link = el("a", "text-[11px] text-indigo-600 hover:underline break-all", url);
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      box.appendChild(link);
    }
    return box;
  }

  function buildEvidence(guide) {
    const frag = document.createDocumentFragment();

    if (guide.scored === false) {
      const warn = el("div", "mb-4 rounded-xl border border-amber-300 bg-amber-50 p-4");
      warn.appendChild(el("p", "text-sm font-semibold text-amber-900", "We could not read this provider's documentation."));
      warn.appendChild(
        el(
          "p",
          "mt-1 text-xs text-amber-900",
          "So this guide is not scored and nothing in it should be read as a description of the app's OAuth setup. What follows is only what the probes actually saw."
        )
      );
      if (Array.isArray(guide.docs_checked) && guide.docs_checked.length) {
        warn.appendChild(el("p", "mt-2 text-xs font-semibold text-amber-900", "Pages we tried:"));
        const list = el("ul", "mt-1 space-y-0.5 text-[11px] text-amber-900");
        guide.docs_checked.forEach((url) => {
          const li = el("li", "break-all");
          const link = el("a", "underline", url);
          link.href = url;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          li.appendChild(link);
          list.appendChild(li);
        });
        warn.appendChild(list);
      }
      warn.appendChild(
        el(
          "p",
          "mt-2 text-xs text-amber-900",
          "If you know the developer docs URL for this app, submit that URL instead of the app name and the guide will be built from the page itself."
        )
      );
      frag.appendChild(warn);
    }

    if (Array.isArray(guide.difficulty_reasons) && guide.difficulty_reasons.length) {
      const box = section("Why this difficulty", `${guide.difficulty_score}/5`);
      const list = el("ul", "mt-2 space-y-1 text-xs text-slate-700 list-disc pl-4");
      guide.difficulty_reasons.forEach((reason) => list.appendChild(el("li", "", reason)));
      box.appendChild(list);
      frag.appendChild(box);
    }

    if (Array.isArray(guide.requirements) && guide.requirements.length) {
      const box = section("Requirements, with the sentence that says so", `${guide.requirements.length}`);
      guide.requirements.forEach((req) => {
        const item = el("div", "mt-3");
        item.appendChild(el("p", "text-xs font-semibold text-slate-900", req.name));
        item.appendChild(el("p", "text-xs text-slate-600", req.detail || ""));
        if (req.quote) item.appendChild(quoteBlock(req.quote, req.source_url));
        box.appendChild(item);
      });
      frag.appendChild(box);
    }

    if (Array.isArray(guide.gates) && guide.gates.length) {
      const box = section("Review gates between dev mode and production", `${guide.gates.length}`);
      guide.gates.forEach((gate) => {
        const item = el("div", "mt-3");
        item.appendChild(
          el("p", "text-xs font-semibold text-slate-900", `${gate.name}${gate.wait ? ` — ${gate.wait}` : ""}`)
        );
        item.appendChild(el("p", "text-xs text-slate-600", gate.trigger || ""));
        if (gate.quote) item.appendChild(quoteBlock(gate.quote, gate.source_url));
        box.appendChild(item);
      });
      frag.appendChild(box);
    }

    if (Array.isArray(guide.probes) && guide.probes.length) {
      const box = section("Live probes", `${guide.probes.length} request(s)`);
      const table = el("table", "mt-2 w-full text-left text-[11px]");
      const head = el("tr", "text-slate-500");
      ["Endpoint", "Status", "What it returned", "Checked"].forEach((h) => head.appendChild(el("th", "py-1 pr-2 font-medium", h)));
      table.appendChild(head);
      guide.probes.forEach((probe) => {
        const row = el("tr", "border-t border-slate-100 align-top");
        const urlCell = el("td", "py-1.5 pr-2 font-mono text-[10px] break-all text-slate-700", probe.url);
        row.appendChild(urlCell);
        row.appendChild(el("td", "py-1.5 pr-2 font-mono", String(probe.status === null || probe.status === undefined ? "—" : probe.status)));
        const outcomeCell = el("td", "py-1.5 pr-2 text-slate-700");
        outcomeCell.appendChild(el("div", "", probe.outcome || ""));
        if (probe.detail) outcomeCell.appendChild(el("div", "text-slate-500", probe.detail));
        row.appendChild(outcomeCell);
        row.appendChild(el("td", "py-1.5 pr-2 text-slate-500", (probe.checked_at || "").replace("T", " ").replace("Z", " UTC")));
        table.appendChild(row);
      });
      box.appendChild(table);
      box.appendChild(
        el(
          "p",
          "mt-2 text-[11px] text-slate-500",
          "Probes call the provider's authorize endpoint with an unregistered client_id. Nothing is created and no account is touched; the error is the evidence."
        )
      );
      frag.appendChild(box);
    }

    if (Array.isArray(guide.blockers) && guide.blockers.length) {
      const box = section("When it breaks", `${guide.blockers.length} known failure(s)`);
      guide.blockers.forEach((blocker) => {
        const item = el("div", "mt-3");
        item.appendChild(el("p", "text-xs font-semibold text-slate-900", blocker.symptom));
        item.appendChild(el("p", "text-xs text-slate-600", `Cause: ${blocker.cause}`));
        item.appendChild(el("p", "text-xs text-slate-600", `Fix: ${blocker.fix}`));
        box.appendChild(item);
      });
      frag.appendChild(box);
    }

    if (Array.isArray(guide.sources) && guide.sources.length) {
      const box = section("What was read", `${guide.sources.length} source(s)`);
      const list = el("ul", "mt-2 space-y-1 text-[11px]");
      guide.sources.forEach((source) => {
        const li = el("li", "break-all");
        const link = el("a", "text-indigo-600 hover:underline", source.title || source.url);
        link.href = source.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        li.appendChild(link);
        if (source.checked_at) li.appendChild(el("span", "ml-1 text-slate-400", `checked ${source.checked_at}`));
        list.appendChild(li);
      });
      box.appendChild(list);
      frag.appendChild(box);
    }

    const share = el("div", "mt-4 flex flex-wrap items-center gap-2");
    const shareBtn = el(
      "button",
      "rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50",
      "Copy share link"
    );
    shareBtn.type = "button";
    shareBtn.addEventListener("click", async () => {
      const url = `${location.origin}${location.pathname}#guide=${encodeURIComponent(guide.id)}`;
      try {
        await navigator.clipboard.writeText(url);
        shareBtn.textContent = "Link copied";
        setTimeout(() => (shareBtn.textContent = "Copy share link"), 1800);
      } catch (error) {
        window.prompt("Copy this link", url);
      }
    });
    share.appendChild(shareBtn);
    share.appendChild(
      el("span", "text-[11px] text-slate-500", "Opens straight on this guide, with its evidence, for anyone with the link.")
    );
    frag.appendChild(share);

    return frag;
  }

  function annotateDetail() {
    const detail = document.getElementById("library-detail");
    if (!detail) return;
    const guide = guideForDetail();
    const existing = detail.querySelector("[data-evidence-layer]");
    if (!guide) return;
    if (existing && existing.dataset.guideId === guide.id) return;
    if (existing) existing.remove();
    const holder = el("div", "");
    holder.dataset.evidenceLayer = "1";
    holder.dataset.guideId = guide.id;
    holder.appendChild(buildEvidence(guide));
    detail.appendChild(holder);
  }

  async function openFromHash() {
    const hash = location.hash || "";
    const match = hash.match(/guide=([^&]+)/);
    if (!match) return;
    const id = decodeURIComponent(match[1]);
    const guide = state.guides.find((g) => g.id === id);
    if (!guide) return;
    // The list renders after its own fetch, so click and then verify the detail
    // panel actually switched. Without this the share link silently showed the
    // first guide instead of the shared one.
    for (let attempt = 0; attempt < 12; attempt += 1) {
      const detail = document.getElementById("library-detail");
      const heading = detail && detail.querySelector("h2");
      if (heading && heading.textContent.trim() === guide.name) return;
      const buttons = Array.from(document.querySelectorAll("#guide-list button"));
      const target = buttons.find((button) => button.textContent.includes(guide.name));
      if (target) target.click();
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    await load();
    await openFromHash();
    const detail = document.getElementById("library-detail");
    if (detail) {
      new MutationObserver(() => annotateDetail()).observe(detail, { childList: true, subtree: true });
    }
    const list = document.getElementById("guide-list");
    if (list) {
      new MutationObserver(() => annotateDetail()).observe(list, { childList: true, subtree: true });
    }
  });
})();
