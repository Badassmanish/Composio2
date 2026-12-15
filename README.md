# OAuth Integration Investigator

Give it an app name. It tells you whether Composio already has a managed OAuth app for it, what the provider will demand before your users can connect, how long approval takes if the docs state a number, and where automation stops and you have to take over in the provider's console.

Every claim in the answer is either a live HTTP probe with its status and timestamp, or a sentence copied from the provider's own documentation with a link that jumps to that sentence. If the docs cannot be read, the answer is **Unrated**: no score, and a list of every URL it tried with what came back. It never fills a gap with a guess.

## What actually works today

Working, run against live provider docs while building this:

- **The live path.** An app it has never seen is resolved, probed, read and assessed in 1–8 seconds. Six cold runs on apps outside the seed list are in `artifacts/live/` and rendered in the artifact.
- **The batch library.** 29 apps built by running the same pipeline over `seed/apps.txt`. Nothing in it is hand-written.
- **The managed-vs-BYO answer.** Read from Composio's public toolkit page, no API key, cached for 15 minutes.
- **Quoted obligations with working links.** 21 quotes in the current library, all re-fetched and confirmed present on the cited page (`scripts/verify_citations.py`).
- **The wait rule.** A stated wait is quoted exactly; no stated wait produces the literal string `wait not stated in docs`. Nothing is borrowed from another provider.
- **The single-file report.** `artifacts/library.html` opens offline, has no external requests, and reads at 375px without horizontal scrolling.

Not working, and visible rather than hidden:

- **Docs portals that need a browser.** The deployment has no Chromium. Pages that answer plain HTTP with a JS shell or a 404 are re-read through Tavily's extract endpoint, which renders them server-side, and that text goes through the same firewall. It fixes page availability, not extraction coverage: a page that never states an obligation still yields no requirement.
- **Anything behind a provider login.** Same cause, same handling.
- **Review gates that live on a page it never fetched.** If the review policy is not on a page linked from the OAuth docs, the pipeline cannot see it. Every guide lists the pages it read so you can check.
- **No console test.** No OAuth app was registered and no review submitted to build this, so every guide carries `console-test-pending`.

## Where the written sections come from

The four sections - what you must configure, scopes, the review gate, gotchas - are built from the deterministic extractor (`src/oauth_investigator/sections.py`). Every requirement and review gate already carries a verbatim sentence and the URL it came from, so the page is complete with no model at all. Gemini is optional polish: it may restate those findings in plainer language, its claims still pass the verifier, and when it 429s or times out the page is the same minus the polish. Measured on production across ten apps outside the seed, the model failed on about half the runs and every run still rendered whatever the extractor had.

## The live app

<https://composio2.vercel.app> is the deployed app: one page, four states, built with Vite, React and Tailwind on shadcn registry components.

- **Empty.** The input, four example chips, and what the result will contain.
- **Researching.** Staged progress with the live trace underneath, so a slow search looks like work rather than a hang.
- **Result.** The verdict (managed or bring your own), what you must configure, scopes, the review gate, gotchas, and quoted evidence with a link to the exact sentence, then the sources and a collapsed audit trail.
- **Failure.** What went wrong, in the pipeline's own words, and a retry.

The page is served as a single self-contained HTML file: `scripts/inline.mjs` folds the built JS and CSS into `public/index.html` after `vite build`. That is not a style choice. Vercel's FastAPI preset publishes only the files that exist in the repository's `public/` directory, so a bundle written into `public/assets` at build time is not served and the page renders blank. Inlining also means the deployed page makes no external asset requests.

Two stages, because a free function cannot hold a long request: `POST /api/stage/read` runs the investigation and returns the result plus the research corpus, and `POST /api/stage/synthesize` turns that corpus into section prose and returns the finished result. The function has `maxDuration` 60, the corpus is trimmed to about 6k characters, and synthesis output is capped. Measured on production: Airtable 2.9s + 2.5s, Calendly 5.7s + 8.2s.

## The live flow

```bash
pip install -e .
python -m oauth_investigator.cli live "Plaid"
```

That prints the terminal state and writes `artifacts/live/plaid.json`. What happens inside, in order:

1. **Resolve.** A name is matched against the seed list, then against the app's own domain. A pasted documentation URL is normalised to the app and fetched directly (state S7). If nothing identifies an app, the run stops at S6 and echoes your input back rather than guessing a similar brand.
2. **Probe Composio.** `docs.composio.dev/toolkits/<slug>.md` is read for `Auth:` and `Composio-managed OAuth available?`. Aliases are handled (`google` → `gmail`, `x` → `twitter`, `microsoft` → `outlook`).
3. **Read the docs.** Curated seed, then the app's homepage links, then one hop to a review or verification page, then `llms.txt`. At most six pages, four at a time, 3 seconds each, and every URL tried is recorded with its status.
4. **Extract.** Sentences from the provider's own docs host only, filtered by the evidence firewall below, with a `#:~:text=` link built for each retained quote.
5. **Decide.** One of ten states, with the evidence that state requires.
6. **Verify the summary.** A deterministic template writes four sentences; a claim verifier checks every number and entity against the fact graph and reverts to verbatim quotes if anything is unsupported.

The same six steps run for every app in the batch library. There is one engine, so a library entry and a live answer cannot disagree.

If you want it over HTTP instead of the CLI, `api/index.py` is a stateless staged endpoint for a free Vercel function: `POST /api/stage/read {"query": "..."}` returns the whole result as JSON, and `POST /api/stage/render` turns a result into the single-file HTML. Stages exist because a free function cannot hold a 60-second request.

## The batch library

```bash
python -m oauth_investigator.cli batch --out artifacts
python scripts/build_artifact.py        # rebuild the single HTML file
```

`seed/apps.txt` holds the 29 apps. The run writes `artifacts/library.json` (the full results, every quote and every attempted URL) and `artifacts/library.html` (the single-file report: the library, the cold runs, the audit traces, the error ledger, the deviation table).

Current shape: 18 S1, 4 S10, 6 S3, 1 S9 — 11 provider-specific requirements and 10 review gates found across the 29. Each guide shows the probe, the difficulty with its reasons, the quoted requirements, the gates with their waits, the agent/human split, what is not established, and a collapsible trace listing every URL tried.

## The ten states, and the evidence each produces

| State | When it happens | What you get |
|---|---|---|
| **S1** | Composio manages the app, docs readable | Scored guide: probe with timestamp and slug, quoted requirements, `console-test-pending` |
| **S2** | Managed, docs unreadable or blocked | Unrated: every attempted URL with its HTTP or DOM status, no score |
| **S3** | Not managed, docs readable | Register-your-own guide: the negative probe, quoted obligations, the handoff boundary |
| **S4** | Not managed, docs unreadable | Unrated: the negative probe plus the attempted-URL list, nothing extrapolated |
| **S5** | No public developer docs found | Unrated: the absence is stated, the search attempts are logged, nothing invented |
| **S6** | The input resolves to no app | Your input echoed back exactly; no nearest brand guessed |
| **S7** | You pasted a docs URL | Normalised to the canonical app and root docs host, fetched directly, then routed to one of the other states |
| **S8** | The app has no OAuth at all | Out of scope, with the quote that shows key-based auth; no score |
| **S9** | A review gate with a stated wait | The verbatim sentence, the exact figure, and a link to that sentence |
| **S10** | A review gate with no stated wait | The literal string `wait not stated in docs` |

S7 is a normalisation step rather than an ending: the result records `normalized_from: "S7"` and continues to its downstream state. S9 and S10 are gate overlays on a scored guide, and the underlying S1/S3 is kept in `base_state`.

### The evidence firewall

A sentence can only become evidence if it passes all of these, in order. Each rejection is recorded with a reason code and appears in the trace.

1. **Provider's own docs host.** Blogs, Q&A sites and marketing pages can be fetched but never quoted. Corporate docs domains are allowed only when named (for example `developer.atlassian.com` for Trello).
2. **A complete sentence.** Sentences split by HTML tags are rejoined until they end; a fragment is dropped rather than shipped half-finished.
3. **Not page chrome.** Navigation, "copy page", a heading fused into a paragraph, timestamps and reference-table rows are rejected.
4. **Not negated or conditional.** "App Review is not required", "doesn't require verification" and "If you cannot submit an App Review request…" are all rejected. A conditional survives only when its main clause states the requirement.
5. **An actual demand.** The sentence must state an obligation, not merely mention the topic.
6. **Not generic OAuth mechanics.** Redirect URIs, client secrets, scopes, token refresh and PKCE are true of every provider, so they evidence nothing about this one. They are counted separately to prove the page was read.
7. **No borrowed waits.** A wait is read only from the gate's own sentence, or the sentence immediately after it when that sentence is about the same gate. Token lifetimes, "updated 26 days ago" and email cadences are rejected. With no figure, the literal string is emitted.

## Run it locally

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e . pytest

pytest -q                                            # 69 tests, no network
python -m oauth_investigator.cli live "Supabase"      # one live run
python -m oauth_investigator.cli batch --out artifacts
python scripts/verify_citations.py artifacts/library.json   # every quote found on its page
python scripts/build_artifact.py                     # rebuild artifacts/library.html
python scripts/build_pdf.py                          # the submission PDF
```

Tests are offline and deterministic: `tests/test_scenarios.py` has one test per state asserting the evidence that state requires, `tests/test_evidence.py` covers the firewall rules, `tests/test_contracts.py` makes invalid states impossible to construct, `tests/test_policy.py` covers the SSRF gateway, `tests/test_render.py` covers the single-file output, and `tests/test_hardening.py` covers the extract fallback on a JS shell and a 404, the structure reader, the synthesis retry and its deterministic floor, the verifier's refusals, the no-search-provider path, cache scoping between investigations, and the four states the page renders.

## Free-tier deviations, and the one real gap

The build runs on free infrastructure only. Where the implementation guide names something paid, the behaviour was kept and the tool changed. Full table in `docs/DEVIATIONS.md`, also rendered inside `artifacts/library.html`.

| Guide | Here | Why |
|---|---|---|
| Pydantic AI + LangGraph | explicit typed state machine + Pydantic contracts | deterministic, no runtime dependency, same ten contracts |
| Redis cache | in-process TTL cache, 900s | Redis is paid; the cache is an optimisation and `cache_hit` is recorded |
| Headless Chromium (tier 2) | HTTP + markdown variants; tier 2 reports itself unavailable | no browser in a free function |
| 60s single request | staged stateless API, 3s/page, 4 workers, 52s deadline | free functions cannot hold 60s |
| OpenTelemetry | per-stage `TraceStep` milliseconds in the artifact | managed observability is paid |
| Semgrep + CodeRabbit | 52 pytest assertions including the policy gateway | paid PR bots; the invariants are executable |
| Docker/microVM gateway | the same gateway in-process before any socket opens | SSRF and host rules preserved, process isolation not |
| Ollama rephraser | deterministic template + claim verifier | no hosted model API; the verifier still vetoes invented tokens |
| GitHub Actions nightly | workflow included, same command run locally | no runner in this environment |
| Vercel deployment | staged API written, not hosted | needs the owner's account |

### The one real gap: the browser tier

The guide assumes a headless Chromium at runtime inside a 60-second budget. A free Vercel function has neither, so there is no honest way to render a JS-only docs portal there.

What this does instead: the fetch path is as good as it can be without a browser (plain HTTP, plus markdown variants — `.md`, `llms.txt`, alternate links — with 3s per page, four at a time, six pages, and a 52-second deadline). When a portal is JS-only or login-walled, the run degrades to S2/S4/S5 and lists every URL it tried with its status.

The browser tier exists in code as a contract (`Fetcher.browser_fetch`). It reports `browser_unavailable` with a reason, and that reason appears in the artifact. It is not simulated, and no second tier is claimed when none ran.

A live example from the cold runs: Webflow returned S5 in 2.4 seconds — `developers.webflow.com/data/docs/oauth` answered 404, the homepage is a JS shell, and the guide lists exactly that instead of scoring the app.

## What this does not claim

- No OAuth app was registered and no review was submitted, so every guide says `console-test-pending`.
- Setup time is an estimate from the number of requirements found, and is labelled as an estimate.
- Approval waits are quoted from the docs, never experienced.
- A review gate on a page the pipeline never fetched is invisible to it, which is why every guide lists what it read.
- The app is deployed and the submission form is untouched: no PDF has been uploaded.
