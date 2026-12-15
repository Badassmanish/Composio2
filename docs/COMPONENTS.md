# Guide component to what was actually used

| Guide component | Used here | Why |
| --- | --- | --- |
| Composio managed-catalog probe | Public toolkit page at docs.composio.dev/toolkits/<slug>.md, parsed for Auth and 'Composio-managed OAuth available?' | Keyless, live, and states the managed/ BYO answer in machine-readable form; the JSON API needs a key. |
| Docs host discovery | Curated seeds per app, then homepage links, then review-page hop, then llms.txt | Deterministic and keyless; no search API, no paid crawler. |
| Zero-key fetcher (tier 1) | httpx with 3s per-page budget, markdown variants (.md, alternate link, llms.txt) | Free, fast, and gets the server-rendered text of most docs sites without a browser. |
| Zero-key fetcher (tier 2) | Contract present, capability reported unavailable with a reason | No Chromium in a free serverless function; the honest answer is degradation to S2/S4 with tried URLs. |
| Deterministic obligation extractor | Regex grammar, topic objects, ranking, fragment rejoining | Auditable line by line; no model can inject a fact. |
| Generic-OAuth denylist | One named pattern list in extract.GENERIC_OAUTH | Redirect URIs, client secrets, scopes and token refresh are true of every provider and evidence nothing about one. |
| Text-fragment citations | W3C #:~:text= anchors built from the first words of each quote | Every quote lands on its sentence; verified by scripts/verify_citations.py against the live page. |
| State machine | machine.investigate with ten explicit outcomes | One engine for batch and live, no free-form generation. |
| Claim verifier | rephrase.verify diffs summary tokens against the fact graph | Any unsupported number or entity reverts the summary to verbatim quotes. |
| Evidence cache | In-process TTL cache, 900s | Redis is paid; the cache is an optimisation and its hits are recorded. |
| Latency control | 3s/page, 4 workers, six-page cap, 52s global deadline | Keeps a live run inside the 60s promise without a browser. |
| Single-file delivery | render.render_artifact: inline CSS/JS, no external assets, 375px layout, 44px tap targets | The guide's mobile requirement, delivered as one file that works offline. |
| Observability | TraceStep with per-stage milliseconds inside the artifact | Paid observability is out of scope; the latency evidence still ships. |
| Error ledger | ledger.LEDGER, rendered inside the artifact | The guide's required artifact: wrong, fixed, and still unknown. |
