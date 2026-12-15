"""Single-file, phone-first HTML delivery.

One file, inlined CSS and JS, zero external requests: no CDN, no fonts, no
images, no analytics. It opens offline from a phone. The layout is one column at
375px with no horizontal scrolling, every tap target is at least 44px tall, the
audit trace collapses, and every citation is a link to the exact sentence via a
``#:~:text=`` fragment.

The console-test-pending badge is not a field anyone can forget: ``_guide_card``
raises if the badge is missing, and ``render_artifact`` asserts the badge count
equals the guide count before returning. A build that loses the badge fails here
rather than shipping.
"""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional, Sequence

from .contracts import CONSOLE_STATUS, WAIT_NOT_STATED, InvestigationResult, TerminalOutcome

CSS = """
:root{--ink:#12161c;--muted:#5b6675;--line:#e2e6ec;--bg:#f6f7f9;--card:#fff;
--ok:#0b6b3a;--warn:#8a4b00;--bad:#a11b1b;--accent:#1f4fd8;--chip:#eef2ff}
*{box-sizing:border-box;min-width:0}
html{-webkit-text-size-adjust:100%}
html,body{margin:0;max-width:100%;overflow-x:hidden}
body{background:var(--bg);color:var(--ink);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:58rem;margin:0 auto;padding:16px 14px 64px}
header.top{border-bottom:1px solid var(--line);padding-bottom:14px;margin-bottom:16px}
h1{font-size:1.5rem;line-height:1.25;margin:0 0 6px}
h2{font-size:1.15rem;margin:28px 0 10px}
h3{font-size:1rem;margin:0 0 6px}
p,li,blockquote,a,dd,dt,td,th{overflow-wrap:anywhere;word-break:break-word}
p{margin:0 0 10px}
.lede{color:var(--muted);margin:0}
.badges{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0 0;padding:0;list-style:none}
.badges li{background:var(--chip);color:var(--accent);border-radius:999px;padding:4px 10px;font-size:.8rem;font-weight:600}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px;margin:0 0 14px}
.card.state-unrated{border-left:4px solid var(--warn)}
.card.state-scored{border-left:4px solid var(--ok)}
.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 8px}
.pill{display:inline-block;border-radius:999px;padding:3px 9px;font-size:.78rem;font-weight:700;letter-spacing:.02em}
.pill.state{background:#eef2ff;color:#1f3bb3}
.pill.managed{background:#e8f5ec;color:var(--ok)}
.pill.byo{background:#fdf1e2;color:var(--warn)}
.pill.diff{background:#eef2ff;color:#1f3bb3}
.pill.wait{background:#f3f0ff;color:#4b2fb3}
.console{display:inline-block;background:#fff4d6;color:#6b4b00;border:1px solid #e9d39a;border-radius:8px;padding:4px 8px;font-size:.78rem;font-weight:700;text-transform:none}
.meta{color:var(--muted);font-size:.85rem;margin:0 0 8px}
a{color:var(--accent)}
a.cite{display:block;min-height:44px;padding:10px 12px;margin:6px 0;border:1px solid var(--line);border-radius:10px;background:#fbfcfe;text-decoration:none;color:var(--ink);font-size:16px}
a.cite:active{background:#eef2ff}
a.cite .q{display:block;font-style:italic}
a.cite .s{display:block;color:var(--muted);font-size:.8rem;margin-top:4px}
ul.plain{list-style:none;margin:0;padding:0}
ul.plain>li{margin:0 0 10px}
ul.bullets{margin:0 0 10px;padding-left:20px}
ul.bullets li{margin:0 0 6px}
details{margin:10px 0 0;border-top:1px solid var(--line);padding-top:8px}
details>summary{min-height:44px;display:flex;align-items:center;cursor:pointer;font-weight:600;font-size:16px;list-style:none}
details>summary::-webkit-details-marker{display:none}
details>summary::before{content:"+";display:inline-block;width:1.2em;color:var(--muted);font-weight:700}
details[open]>summary::before{content:"-"}
.trace-list{margin:8px 0 0;padding:0;list-style:none}
.trace-list li{border-left:2px solid var(--line);padding:0 0 10px 12px;margin:0 0 10px}
.trace-list .stage{font-weight:700;font-size:.85rem;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
.trace-list .ms{color:var(--muted);font-size:.78rem}
.attempt{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.8rem;margin:0 0 6px;color:var(--ink)}
.attempt .st{color:var(--bad);font-weight:700}
.attempt .ok{color:var(--ok);font-weight:700}
.filters{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0 14px}
.filters button{min-height:44px;min-width:44px;padding:10px 14px;border-radius:10px;border:1px solid var(--line);background:#fff;font-size:16px;font-weight:600;color:var(--ink)}
.filters button[aria-pressed="true"]{background:var(--accent);color:#fff;border-color:var(--accent)}
table.ledger{width:100%;border-collapse:collapse;font-size:.9rem}
table.ledger th,table.ledger td{border:1px solid var(--line);padding:8px;text-align:left;vertical-align:top}
table.ledger th{background:#f1f3f7}
.kv{display:grid;grid-template-columns:1fr;gap:2px;margin:0 0 10px}
.kv dt{font-weight:700;font-size:.85rem;color:var(--muted)}
.kv dd{margin:0 0 8px}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.82rem}
.note{background:#fffdf5;border:1px solid #efe3bf;border-radius:10px;padding:10px 12px;margin:10px 0}
.foot{margin-top:28px;padding-top:12px;border-top:1px solid var(--line);color:var(--muted);font-size:.85rem}
@media (max-width:420px){
  .wrap{padding:12px 10px 56px}
  h1{font-size:1.32rem}
  table.ledger,table.ledger thead,table.ledger tbody,table.ledger th,table.ledger td,table.ledger tr{display:block;width:100%}
  table.ledger thead{display:none}
  table.ledger tr{border:1px solid var(--line);border-radius:10px;margin:0 0 10px;padding:6px}
  table.ledger td{border:0;border-bottom:1px dashed var(--line);padding:6px 4px}
  table.ledger td:last-child{border-bottom:0}
  table.ledger td::before{content:attr(data-label);display:block;font-weight:700;font-size:.75rem;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
}
"""

JS = """
(function(){
  var buttons=document.querySelectorAll('[data-filter]');
  var cards=document.querySelectorAll('[data-state]');
  buttons.forEach(function(b){
    b.addEventListener('click',function(){
      var want=b.getAttribute('data-filter');
      buttons.forEach(function(x){x.setAttribute('aria-pressed', x===b ? 'true':'false');});
      cards.forEach(function(c){
        c.hidden = !(want==='all' || c.getAttribute('data-state')===want);
      });
    });
  });
})();
"""


def esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _host(url: str) -> str:
    try:
        from urllib.parse import urlparse

        return (urlparse(url).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return ""


def _attempt_line(attempt) -> str:
    cls = "ok" if attempt.outcome == "ok" else "st"
    detail = f" - {esc(attempt.detail)}" if attempt.detail else ""
    chars = f", {attempt.prose_chars} chars read" if attempt.prose_chars else ""
    return (
        f'<div class="attempt"><span class="{cls}">{esc(attempt.human_status)}</span> '
        f"{esc(attempt.url)} ({esc(attempt.tier)}{chars}){detail}</div>"
    )


def _guide_card(result: InvestigationResult, index: int) -> str:
    outcome = result.outcome
    scored = result.guide is not None
    card_class = "state-scored" if scored else "state-unrated"
    managed_pill = (
        '<span class="pill managed">Composio-managed OAuth</span>'
        if result.probe.managed_oauth
        else '<span class="pill byo">Register your own OAuth app</span>'
    )
    parts: List[str] = [
        f'<article class="card {card_class}" data-state="{esc(outcome.value)}" id="app-{esc(result.app.slug or index)}">',
        f'<div class="row"><h3>{esc(result.app.name or result.app.raw_input)}</h3>'
        f'<span class="pill state">{esc(outcome.value)} - {esc(result.outcome_label)}</span></div>',
        '<div class="row">',
        managed_pill,
        f'<span class="console">{esc(CONSOLE_STATUS)}</span>',
    ]
    if scored and result.guide:
        parts.append(f'<span class="pill diff">{esc(result.guide.difficulty.label)} {result.guide.difficulty.score}/5</span>')
        wait_text = WAIT_NOT_STATED
        for gate in result.guide.gates:
            if gate.wait.status == "stated" and gate.wait.phrase:
                wait_text = gate.wait.phrase
                break
        parts.append(f'<span class="pill wait">Approval wait: {esc(wait_text)}</span>')
        parts.append(f'<span class="pill diff">Setup {esc(result.guide.setup_estimate)}</span>')
    parts.append("</div>")

    if result.app.normalized_from == "S7":
        parts.append(f'<p class="meta">Pasted URL normalised: {esc(result.app.raw_input)}</p>')
    parts.append(
        f'<p class="meta">Probe: {esc(result.probe.url or "not probed")} - '
        f"{esc(result.probe.http_status or 'no status')} - managed: "
        f"{'yes' if result.probe.managed_oauth else ('no' if result.probe.managed_oauth is False else 'unknown')} - "
        f"auth: {esc(', '.join(result.probe.auth_schemes) or 'none listed')}</p>"
    )

    if result.summary and result.summary.verified:
        parts.append(f"<p>{esc(result.summary.text)}</p>")
    elif result.summary and result.summary.reverted:
        parts.append(
            '<p class="note">Summary rejected by the claim verifier '
            f"(unsupported tokens: {esc(', '.join(result.summary.rejected_tokens))}). "
            "Only verbatim quotes are shown.</p>"
        )

    if not scored:
        parts.append(
            "<p><strong>Unrated.</strong> No score, no invented requirements. "
            "Every URL tried is listed below with its HTTP or DOM status.</p>"
        )
        if result.outcome is TerminalOutcome.S5_NO_DOCS:
            parts.append("<p>No public developer documentation could be found for this app.</p>")
        if result.outcome is TerminalOutcome.S8_NO_OAUTH:
            parts.append("<p>This app does not offer OAuth; it is out of scope for an OAuth setup guide.</p>")
        if result.outcome is TerminalOutcome.S6_UNRESOLVED:
            parts.append(f"<p>Input echoed back unchanged: <span class=\"mono\">{esc(result.app.raw_input)}</span>. No nearest brand name was guessed.</p>")

    if result.non_oauth_quote is not None:
        quote = result.non_oauth_quote
        parts.append("<h3>Auth evidence</h3>")
        parts.append(
            f'<a class="cite" href="{esc(quote.fragment_url)}" target="_blank" rel="noopener">'
            f'<span class="q">"{esc(quote.text)}"</span>'
            f'<span class="s">{esc(quote.page_title or _host(quote.url))} - {esc(_host(quote.url))} - opens the sentence</span></a>'
        )

    if scored and result.guide:
        if result.guide.requirements:
            parts.append("<h3>What the provider requires</h3><ul class=\"plain\">")
            for requirement in result.guide.requirements:
                quote = requirement.quote
                parts.append(
                    "<li>"
                    f"<strong>{esc(requirement.name)}</strong>"
                    f'<a class="cite" href="{esc(quote.fragment_url)}" target="_blank" rel="noopener">'
                    f'<span class="q">"{esc(quote.text)}"</span>'
                    f'<span class="s">{esc(quote.page_title or _host(quote.url))} - {esc(_host(quote.url))} - opens the sentence</span></a>'
                    f'<div class="meta">{esc(requirement.why_it_matters)}</div>'
                    "</li>"
                )
            parts.append("</ul>")
        else:
            parts.append("<p>No provider-specific requirement was found in the pages read.</p>")

        if result.guide.gates:
            parts.append("<h3>Review gates</h3><ul class=\"plain\">")
            for gate in result.guide.gates:
                quote = gate.quote
                parts.append(
                    "<li>"
                    f"<strong>{esc(gate.name)}</strong>"
                    f'<a class="cite" href="{esc(quote.fragment_url)}" target="_blank" rel="noopener">'
                    f'<span class="q">"{esc(quote.text)}"</span>'
                    f'<span class="s">{esc(quote.page_title or _host(quote.url))} - {esc(_host(quote.url))} - opens the sentence</span></a>'
                    f'<div class="meta">Wait: {esc(gate.wait.display)}'
                    f"{' (' + str(gate.wait.days) + ' days)' if gate.wait.days else ''} - trigger: {esc(gate.trigger)}</div>"
                    "</li>"
                )
            parts.append("</ul>")
        else:
            parts.append(f"<p>No review gate was found. Approval wait: {esc(WAIT_NOT_STATED)}.</p>")

        parts.append("<h3>Agent does / you do</h3>")
        parts.append("<ul class=\"bullets\">")
        for item in result.guide.agent_can_do:
            parts.append(f"<li>Agent: {esc(item)}</li>")
        for item in result.guide.human_must_do:
            parts.append(f"<li>You: {esc(item)}</li>")
        parts.append("</ul>")
        parts.append("<h3>Why this score</h3><ul class=\"bullets\">")
        for reason in result.guide.difficulty.reasons:
            parts.append(f"<li>{esc(reason)}</li>")
        parts.append("</ul>")

    if result.uncertainties:
        parts.append("<h3>What is not established</h3><ul class=\"bullets\">")
        for item in result.uncertainties:
            parts.append(f"<li>{esc(item)}</li>")
        parts.append("</ul>")

    # Collapsible audit trace, with every attempted URL.
    parts.append(f'<details><summary>Audit trace ({len(result.trace)} steps, {len(result.docs.attempts)} URLs tried)</summary>')
    parts.append('<ul class="trace-list">')
    for step in result.trace:
        parts.append(
            f'<li><div class="stage">{esc(step.stage)} <span class="ms">{step.elapsed_ms} ms</span></div>'
            f"<div>{esc(step.detail)}</div></li>"
        )
    parts.append("</ul>")
    if result.docs.attempts:
        parts.append("<h3>URLs tried</h3>")
        for attempt in result.docs.attempts:
            parts.append(_attempt_line(attempt))
    if result.docs.pages:
        parts.append("<h3>Pages read</h3><ul class=\"bullets\">")
        for page in result.docs.pages:
            parts.append(f'<li class="mono">{esc(page.url)} ({page.prose_chars} chars, {esc(page.tier)})</li>')
        parts.append("</ul>")
    parts.append("</details>")
    parts.append("</article>")

    html_out = "\n".join(parts)
    if CONSOLE_STATUS not in html_out:
        raise AssertionError("every guide card must carry the console-test-pending badge")
    return html_out


def render_artifact(
    results: Sequence[InvestigationResult],
    *,
    cold_runs: Sequence[InvestigationResult] = (),
    ledger: Sequence[Dict[str, str]] = (),
    deviations: Sequence[Dict[str, str]] = (),
    components: Sequence[Dict[str, str]] = (),
    title: str = "OAuth Integration Investigator & Library",
    subtitle: str = "Deterministic OAuth setup assessment: managed vs BYO, review gates, quoted waits, every citation anchored to the sentence.",
    generated_at: Optional[datetime] = None,
) -> str:
    generated_at = generated_at or datetime.now(timezone.utc)
    states = [r.outcome.value for r in results]
    counts: Dict[str, int] = {}
    for state in states:
        counts[state] = counts.get(state, 0) + 1

    body: List[str] = []
    body.append(
        "<header class=\"top\">"
        f"<h1>{esc(title)}</h1>"
        f"<p class=\"lede\">{esc(subtitle)}</p>"
        "<ul class=\"badges\">"
        "<li>Zero API keys</li>"
        "<li>Every guide console-test-pending</li>"
        "<li>Verbatim quotes only</li>"
        "<li>No borrowed wait times</li>"
        f"<li>{len(results)} guides</li>"
        "</ul>"
        "</header>"
    )
    body.append(
        "<div class=\"note\"><strong>What this file is.</strong> A single self-contained page: the batch library, "
        "the live cold runs, the audit traces and the error ledger, with no external requests. "
        "No OAuth app was registered and no review was submitted to produce it, which is why every guide says "
        f"<code>{esc(CONSOLE_STATUS)}</code>. A quote is a link: tap it and the browser jumps to that sentence on the "
        "provider's own page.</div>"
    )

    body.append("<h2>Ten terminal states</h2>")
    body.append("<ul class=\"bullets\">")
    for state in TerminalOutcome:
        label = {
            "S1": "Managed by Composio, docs readable: scored guide.",
            "S2": "Managed by Composio, docs unreadable: Unrated, every URL listed.",
            "S3": "Not managed, docs readable: register-your-own guide.",
            "S4": "Not managed, docs unreadable: Unrated, every URL listed.",
            "S5": "No public developer docs exist: Unrated, nothing invented.",
            "S6": "Input resolves to nothing: echoed back, no nearest brand guessed.",
            "S7": "Docs URL pasted: normalised to the app, then routed to S1-S10.",
            "S8": "No OAuth support: out of scope, with the auth quote.",
            "S9": "Review gate with a stated wait: quote plus the exact figure.",
            "S10": "Review gate with no stated wait: the literal string \"wait not stated in docs\".",
        }[state.value]
        body.append(f"<li><strong>{esc(state.value)}</strong> {esc(label)}</li>")
    body.append("</ul>")

    body.append("<h2>The library</h2>")
    filters = ['<button type="button" data-filter="all" aria-pressed="true">All</button>']
    for state in sorted(counts):
        filters.append(
            f'<button type="button" data-filter="{esc(state)}" aria-pressed="false">{esc(state)} ({counts[state]})</button>'
        )
    body.append('<div class="filters">' + "".join(filters) + "</div>")
    for index, result in enumerate(results):
        body.append(_guide_card(result, index))

    if cold_runs:
        body.append("<h2>Live path, run cold on apps outside the seed list</h2>")
        body.append(
            "<p>These runs were not replayed from the library. Each one took an app name the pipeline had never seen, "
            "resolved it, probed Composio, fetched the provider's docs and extracted obligations in a single live run. "
            "The trace below each result is the run's own record, timings included.</p>"
        )
        for index, result in enumerate(cold_runs):
            body.append(_guide_card(result, 1000 + index))

    if ledger:
        body.append("<h2>Error and correction ledger</h2>")
        body.append(
            "<p>Real false positives found while rebuilding this, with what was wrong and what fixed it. "
            "Each one was a sentence the pipeline was willing to publish and should not have been.</p>"
        )
        body.append('<table class="ledger"><thead><tr>'
                    '<th>App / scenario</th><th>What was tested</th><th>What was wrong</th>'
                    '<th>Correction applied</th><th>Still unknown</th></tr></thead><tbody>')
        for entry in ledger:
            body.append(
                "<tr>"
                f'<td data-label="App / scenario">{esc(entry.get("app", ""))}</td>'
                f'<td data-label="What was tested">{esc(entry.get("tested", ""))}</td>'
                f'<td data-label="What was wrong">{esc(entry.get("wrong", ""))}</td>'
                f'<td data-label="Correction applied">{esc(entry.get("fix", ""))}</td>'
                f'<td data-label="Still unknown">{esc(entry.get("unknown", ""))}</td>'
                "</tr>"
            )
        body.append("</tbody></table>")

    if deviations:
        body.append("<h2>Deviations from the implementation guide</h2>")
        body.append(
            "<p>Every place this build differs from the guide, and why. The constraint that outranks the guide is "
            "free-tier only: no Redis, no managed observability, no paid review bots, no hosted model API.</p>"
        )
        body.append('<table class="ledger"><thead><tr><th>Guide says</th><th>What this build does</th><th>Why</th>'
                    '<th>Behaviour preserved?</th></tr></thead><tbody>')
        for entry in deviations:
            body.append(
                "<tr>"
                f'<td data-label="Guide says">{esc(entry.get("guide", ""))}</td>'
                f'<td data-label="This build">{esc(entry.get("build", ""))}</td>'
                f'<td data-label="Why">{esc(entry.get("why", ""))}</td>'
                f'<td data-label="Behaviour preserved">{esc(entry.get("preserved", ""))}</td>'
                "</tr>"
            )
        body.append("</tbody></table>")

    if components:
        body.append("<h2>Guide component to what was actually used</h2>")
        body.append('<table class="ledger"><thead><tr><th>Guide component</th><th>Used here</th><th>Why</th></tr></thead><tbody>')
        for entry in components:
            body.append(
                "<tr>"
                f'<td data-label="Guide component">{esc(entry.get("component", ""))}</td>'
                f'<td data-label="Used here">{esc(entry.get("used", ""))}</td>'
                f'<td data-label="Why">{esc(entry.get("why", ""))}</td>'
                "</tr>"
            )
        body.append("</tbody></table>")

    body.append(
        "<div class=\"foot\">"
        f"Generated {esc(generated_at.strftime('%Y-%m-%d %H:%M UTC'))}. "
        f"Schema {esc(results[0].schema_version if results else '1.0')}. "
        "Deterministic core: no model is used to extract or to phrase. "
        "Every number in this file is either a count produced by the pipeline or a figure quoted from a provider page."
        "</div>"
    )

    document = (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1, viewport-fit=cover\">"
        f"<title>{esc(title)}</title><style>{CSS}</style></head><body><div class=\"wrap\">"
        + "\n".join(body)
        + f"</div><script>{JS}</script></body></html>"
    )

    badge_count = document.count(CONSOLE_STATUS)
    if results and badge_count < len(results):
        raise AssertionError(
            f"console-test-pending badge missing on some guides: {badge_count} badges for {len(results)} guides"
        )
    for needle in ("http://", "https://"):
        for external in _external_asset_refs(document):
            raise AssertionError(f"single-file output must not reference external assets: {external}")
    return document


def _external_asset_refs(document: str) -> List[str]:
    """Only asset-loading references count; citation links are navigation."""
    import re

    bad: List[str] = []
    for pattern in (r"<script[^>]+src=", r"<link[^>]+href=", r"<img[^>]+src=", r"@import", r"url\(https?:"):
        bad.extend(match.group(0) for match in re.finditer(pattern, document, re.IGNORECASE))
    return bad
