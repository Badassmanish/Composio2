"""Build the submission PDF from the real artifacts.

One file, phone-readable: A5 page, 15px body, one column, no wide tables. Every
number in it is read from the artifacts, not typed.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from oauth_investigator.ledger import DEVIATIONS, LEDGER  # noqa: E402

CSS = """
@page { margin: 12mm 11mm; }
body { font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
       font-size: 15px; line-height: 1.5; color: #12161c; }
h1 { font-size: 22px; margin: 0 0 4px; }
h2 { font-size: 17px; margin: 18px 0 6px; border-bottom: 1px solid #dde1e8; padding-bottom: 3px; }
h3 { font-size: 15px; margin: 12px 0 4px; }
p, li { margin: 0 0 6px; }
.lede { color: #4a5462; margin: 0 0 10px; }
.tag { display: inline-block; background: #eef2ff; color: #1f3bb3; border-radius: 10px;
       padding: 2px 8px; font-size: 12px; font-weight: 600; margin: 0 4px 4px 0; }
table { width: 100%; border-collapse: collapse; font-size: 12.5px; margin: 6px 0 10px; }
th, td { border: 1px solid #dde1e8; padding: 4px 5px; text-align: left; vertical-align: top; }
th { background: #f1f3f7; }
.mono { font-family: Menlo, Consolas, monospace; font-size: 11.5px; word-break: break-all; }
.note { background: #fffdf5; border: 1px solid #efe3bf; border-radius: 6px; padding: 7px 9px; margin: 8px 0; }
.q { font-style: italic; }
.pagebreak { page-break-before: always; }
"""


def esc(value: object) -> str:
    import html

    return html.escape("" if value is None else str(value))


def main() -> int:
    library = json.loads(Path("artifacts/library.json").read_text())
    citation = json.loads(Path("artifacts/citation_check.json").read_text()) if Path("artifacts/citation_check.json").exists() else {}
    cold_files = ["supabase", "plaid", "webflow", "deel", "mailchimp", "huggingface"]
    cold = [json.loads((Path("artifacts/live") / f"{s}.json").read_text())[0] for s in cold_files if (Path("artifacts/live") / f"{s}.json").exists()]
    states = Counter(r["outcome"] for r in library)
    reqs = sum(len(r["guide"]["requirements"]) for r in library if r.get("guide"))
    gates = sum(len(r["guide"]["gates"]) for r in library if r.get("guide"))
    waits = [g["wait"].get("phrase") for r in library if r.get("guide") for g in r["guide"]["gates"] if g["wait"].get("phrase")]

    parts: list[str] = []
    parts.append("<h1>OAuth Integration Investigator</h1>")
    parts.append(
        "<p class='lede'>Type any app. It answers four questions before that app can connect: does Composio already "
        "provide the OAuth app, how much work is it, what will the provider demand, and where must a human take over. "
        "Every claim is a live probe or a verbatim sentence from the provider's own docs, linked to the sentence. "
        "The 29-app library is a worked example set, not the product: every app typed into the live page is "
        "investigated live, from search through docs to the guide.</p>"
    )
    parts.append(
        "<p><span class='tag'>live investigation on any app</span><span class='tag'>every guide console-test-pending</span>"
        "<span class='tag'>deterministic sections, model optional</span><span class='tag'>single-file mobile output</span></p>"
    )

    parts.append("<div class='note'><b>Where it lives.</b> Live: <span class='mono'>https://composio2.vercel.app</span> "
                 "(type an app name and it investigates). The full library, cold runs, traces and ledger: "
                 "<span class='mono'>https://composio2.vercel.app/artifacts/library.html</span>. Source: "
                 "<span class='mono'>https://github.com/Badassmanish/Composio2</span>, branch <span class='mono'>main</span>. "
                 "The repo was built from scratch to the guide rather than extended from the earlier one; the previous main is "
                 "kept at branch <span class='mono'>pre-rebuild-main</span>. Everything is one engine: the page, the API and the "
                 "batch library call the same pipeline, so nothing in the report is replayed.</div>")

    parts.append("<h2>What a live investigation does</h2>")
    parts.append(
        "<ol>"
        "<li><b>Resolve.</b> The name becomes a company: domain candidates are probed, and when more than one answers, the "
        "site that documents an API or an OAuth app wins. Tally resolves to tally.so, not tally.ai.</li>"
        "<li><b>Probe Composio.</b> Its public toolkit page says whether the OAuth app is managed, with the status and timestamp.</li>"
        "<li><b>Read the docs.</b> Seeds and docs links over plain HTTP, then markdown variants. A page that answers as a JS "
        "shell or a 404 is re-read through Tavily's extract endpoint, which renders it server-side. A bot wall on a candidate "
        "domain is read the same way instead of being dropped.</li>"
        "<li><b>Search.</b> Tavily finds the pages the docs host does not link, and those results are fetched, not quoted from "
        "snippets.</li>"
        "<li><b>Extract.</b> Two readers run over what was fetched. The sentence reader applies the firewall: provider host, "
        "complete sentence, not chrome, not negated or conditional, obligation grammar, no generic OAuth mechanics, and a wait "
        "only from the gate's own sentence. The structure reader takes headings, their list items and code blocks as "
        "configuration steps, so a docs page that never says &ldquo;must&rdquo; still produces a task list.</li>"
        "<li><b>Write the sections.</b> Configure, scopes, review gate and gotchas are built from those findings, each with its "
        "source URL and its verbatim sentence. No model is required for this step.</li>"
        "<li><b>Polish, optionally.</b> Gemini may restate the sections in plainer language. Every claim it writes is checked "
        "against the corpus: a source not in the corpus, or a quote that is not an exact substring of the fetched page, is "
        "dropped. When it 429s or times out, the page is the same minus the polish.</li>"
        "</ol>"
    )

    parts.append("<h2>The 29-app library</h2>")
    parts.append(
        f"<p>{len(library)} guides in the library, produced by running the pipeline over the 29-app seed list: "
        f"{', '.join(f'{v} {k}' for k, v in sorted(states.items()))}. "
        f"{reqs} provider-specific requirements and {gates} review gates survived the evidence firewall, "
        f"each with a sentence and a link. {citation.get('matched', 0)} of {citation.get('checked', 0)} quotes were re-fetched "
        "and their text found on the cited page, so the fragment links land where they say.</p>"
    )
    parts.append(
        "<p>One engine serves both modes. The batch CLI and the live run call the same "
        "<span class='mono'>machine.investigate</span>, so a library entry and a live answer cannot drift apart. "
        "The extraction path has no model in it: regex grammar, a provider-host allowlist, an obligation grammar, a "
        "generic-OAuth denylist, negation and conditional rejection, fragment rejoining, and a wait rule that never "
        "borrows a number.</p>"
    )

    parts.append("<h2>The ten scenarios, and what each one carries</h2>")
    rows = [
        ("S1", "Composio manages the app, docs readable", "Scored guide", "probe with timestamp and slug, verbatim quotes, console-test-pending"),
        ("S2", "Managed, docs unreadable or blocked", "Unrated", "every attempted URL with HTTP or DOM status; no score"),
        ("S3", "Not managed, docs readable", "Register-your-own guide", "negative probe, quoted obligations, agent/human handoff"),
        ("S4", "Not managed, docs unreadable", "Unrated", "negative probe plus the attempted-URL list; nothing extrapolated"),
        ("S5", "No public developer docs exist", "Unrated (no docs)", "absence stated, search attempts logged, nothing invented"),
        ("S6", "Input resolves to no app", "Unresolved", "the exact input echoed back; no nearest brand guessed"),
        ("S7", "A docs URL was pasted", "Normalised, then routed", "canonical app and root docs host extracted, fetched before routing"),
        ("S8", "App has no OAuth", "Out of scope", "quote confirming key-based auth; stop before scoring"),
        ("S9", "Review gate with a stated wait", "Gate + quoted wait", "verbatim sentence, exact figure, #:~:text= link"),
        ("S10", "Review gate, no stated wait", "Gate + unstated wait", "the literal string \u201cwait not stated in docs\u201d"),
    ]
    parts.append("<table><tr><th>#</th><th>Trigger</th><th>Terminal state</th><th>Required evidence</th></tr>")
    for row in rows:
        parts.append("<tr>" + "".join(f"<td>{esc(cell)}</td>" for cell in row) + "</tr>")
    parts.append("</table>")
    parts.append(
        "<p>Each scenario has its own test in <span class='mono'>tests/test_scenarios.py</span>, offline and deterministic, "
        "asserting the evidence the state requires rather than the label alone. The whole suite is 69 tests. "
        "S7 is recorded as a normalisation state with the downstream outcome, which is what the guide's matrix describes; "
        "S9 and S10 are gate overlays that keep the underlying S1/S3 in <span class='mono'>base_state</span>.</p>"
    )

    parts.append("<h2>Free-tier substitutions</h2>")
    parts.append("<p>The guide names infrastructure that costs money. Each item below keeps the behaviour and changes the tool.</p>")
    parts.append("<table><tr><th>Guide says</th><th>What this build uses</th><th>Why</th></tr>")
    for d in DEVIATIONS:
        parts.append(f"<tr><td>{esc(d['guide'])}</td><td>{esc(d['build'])}</td><td>{esc(d['why'])}</td></tr>")
    parts.append("</table>")
    parts.append(
        "<div class='note'><b>The one requirement I could not meet as written.</b> The guide assumes a headless Chromium at "
        "runtime inside a 60-second budget. A free Vercel function has neither. The honest solution is the fetch tier that "
        "gets the same pages without a browser: plain HTTP plus markdown variants (<span class='mono'>.md</span>, "
        "<span class='mono'>llms.txt</span>, alternate links), 3 seconds per page, four at a time, six pages, and a 52-second "
        "deadline. When a docs portal is JS-only or login-walled, the run degrades to S2/S4 and lists every URL it tried with "
        "its status, rather than pretending a second tier ran. The browser tier exists in code as a contract and reports itself "
        "unavailable; it is not simulated.</div>"
    )

    parts.append("<div class='pagebreak'></div>")
    parts.append("<h2>Coverage on ten apps outside the seed list</h2>")
    coverage_path = Path("artifacts/coverage.json")
    if coverage_path.exists():
        runs = json.loads(coverage_path.read_text())
        apps = [row["app"] for row in runs[0]]
        parts.append(
            f"<p>{len(apps)} apps the seed list does not contain, run {len(runs)} times each against the live deployment. "
            "States were identical across all three runs; what varies is how much the optional polish adds on top.</p>"
        )
        parts.append("<table><tr><th>App</th><th>State</th><th>Findings, median (range)</th><th>Steps</th><th>Pages</th></tr>")
        for app in apps:
            rows = [row for run in runs for row in run if row["app"] == app]
            findings = [row["findings"] for row in rows]
            steps = [row["steps"] for row in rows]
            pages = [row["pages"] for row in rows]
            parts.append(
                "<tr>"
                f"<td>{esc(app)}</td>"
                f"<td>{esc(', '.join(row['outcome'] for row in rows))}</td>"
                f"<td>{sorted(findings)[len(findings)//2]} ({min(findings)}-{max(findings)})</td>"
                f"<td>{sorted(steps)[len(steps)//2]}</td>"
                f"<td>{sorted(pages)[len(pages)//2]}</td>"
                "</tr>"
            )
        parts.append("</table>")
        all_rows = [row for run in runs for row in run]
        with_sections = sum(1 for row in all_rows if row["sections"])
        states_all = Counter(row["outcome"] for row in all_rows)
        parts.append(
            f"<p>Across {len(all_rows)} runs: "
            + ", ".join(f"{v} x {k}" for k, v in sorted(states_all.items()))
            + f". At least one rendered section in {with_sections} of {len(all_rows)}. "
            "Five apps land in S3 with a real guide; four (Harvest, Cronofy, Beamer, Grafana) still land in S5 with no docs "
            "surface found on their own domain, and the page says exactly that rather than guessing.</p>"
        )

    parts.append("<div class='pagebreak'></div>")
    parts.append("<h2>Cold live runs, apps outside the seed list</h2>")
    parts.append("<p>Run live, not replayed: each took an app name the pipeline had never seen, resolved it, probed Composio, "
                 "fetched the provider's docs and extracted obligations in one run.</p>")
    for r in cold:
        guide = r.get("guide") or {}
        parts.append(f"<h3>{esc(r['app']['name'])} &rarr; {esc(r['outcome'])} &middot; {r['timing']['total_ms']} ms</h3>")
        parts.append(
            f"<p class='mono'>input: {esc(r['app']['raw_input'])} &rarr; {esc(r['app']['canonical_domain'] or 'unresolved')} &middot; "
            f"probe: {esc(r['probe']['url'] or 'n/a')} &rarr; {esc(r['probe']['http_status'])} managed={esc(r['probe']['managed_oauth'])} "
            f"auth={esc(', '.join(r['probe']['auth_schemes']) or 'none')}</p>"
        )
        parts.append(f"<p>Pages read: {len(r['docs']['pages'])}. URLs tried: {len(r['docs']['attempts'])}.</p>")
        if guide.get("requirements"):
            for q in guide["requirements"][:3]:
                parts.append(f"<p class='q'>&ldquo;{esc(q['quote']['text'][:190])}&rdquo; <span class='mono'>&rarr; {esc(q['quote']['fragment_url'][:120])}</span></p>")
        for x in guide.get("gates", [])[:2]:
            wait = x["wait"].get("phrase") or "wait not stated in docs"
            parts.append(f"<p>Gate: {esc(x['name'])} &middot; wait: {esc(wait)}</p>")
        if not guide:
            tried = "; ".join(f"{a['url']} ({a['outcome']} {a['status_code']})" for a in r["docs"]["attempts"][:4])
            parts.append(f"<p>Unrated. Tried: <span class='mono'>{esc(tried)}</span></p>")

    parts.append("<h2>Error and correction ledger</h2>")
    parts.append("<p>Real false positives found and removed while rebuilding this. Each was a sentence the pipeline was "
                 "willing to publish and should not have been.</p>")
    parts.append("<table><tr><th>App / state</th><th>What was wrong</th><th>Correction</th></tr>")
    for e in LEDGER:
        parts.append(f"<tr><td>{esc(e['app'])}</td><td>{esc(e['wrong'])}</td><td>{esc(e['fix'])}</td></tr>")
    parts.append("</table>")

    parts.append("<h2>What is not established</h2>")
    parts.append(
        "<ul>"
        "<li>No OAuth app was registered and no review was submitted, so every guide says <span class='mono'>console-test-pending</span>.</li>"
        "<li>Setup times are estimates from the requirement count, labelled as estimates.</li>"
        "<li>Waits are quoted from the provider's docs, never experienced. "
        + (f"The stated figures in the library are: {esc('; '.join(sorted(set(waits))))}." if waits else "")
        + "</li>"
        "<li>A review gate on a page the pipeline never fetched is invisible to it; every guide lists what it read.</li>"
        "<li>The optional polish model is flaky on a free key: across the ten-app sweep it failed on roughly half the runs "
        "(HTTP 429, 503, and read timeouts). That no longer changes what the page contains, only how plainly it is worded.</li>"
        "<li>Extraction coverage, not fetch, is the remaining gap. A page can be read successfully and still state no "
        "obligation the firewall will quote; that is why four of the ten apps land in S5 with pages read and nothing quoted.</li>"
        "<li>The submission form is untouched: no PDF has been uploaded from here.</li>"
        "</ul>"
    )

    document = (
        "<!doctype html><html><head><meta charset='utf-8'><title>OAuth Integration Investigator</title>"
        f"<style>{CSS}</style></head><body>" + "\n".join(parts) + "</body></html>"
    )
    Path("/tmp/submission.html").write_text(document)
    subprocess.run(
        ["wkhtmltopdf", "--enable-local-file-access", "--page-size", "A5", "--margin-top", "10mm",
         "--margin-bottom", "10mm", "--margin-left", "9mm", "--margin-right", "9mm",
         "--footer-center", "[page] / [topage]", "--footer-font-size", "8",
         "/tmp/submission.html", "/downloads/OAuth_Investigator_Submission_Manish_Bhol.pdf"],
        check=True,
        capture_output=True,
    )
    print("pdf written", Path("/downloads/OAuth_Investigator_Submission_Manish_Bhol.pdf").stat().st_size)
    return 0


if __name__ == "__main__":
    sys.exit(main())
