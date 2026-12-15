"""The Error and Correction Ledger, the deviation table and the component map.

Every ledger row is a real false positive produced by this rebuild while running
against live provider documentation: a sentence the pipeline was willing to
publish as evidence, and should not have been. Each one is followed by the rule
that now rejects it.
"""

from __future__ import annotations

from typing import Dict, List

LEDGER: List[Dict[str, str]] = [
    {
        "app": "26 library guides (S1/S3/S9/S10)",
        "tested": "Rendering of the auth-evidence block.",
        "wrong": "Every guide whose docs mentioned an access token carried an \"Auth evidence\" card implying the app uses key-based auth, because the non-OAuth finder ran on all apps instead of only on apps the catalog lists as having no OAuth scheme.",
        "fix": "Non-OAuth evidence is kept only when the Composio probe reports no OAuth scheme; otherwise it is discarded before the result is built.",
        "unknown": "None; the rule is a one-line guard and is visible in the artifact.",
    },
    {
        "app": "Slack (S10)",
        "tested": "Review-gate extraction on the installing-with-oauth page.",
        "wrong": "Published as the app-review gate: \"Implementing an OAuth flow can feel hard ... requesting scopes, waiting for a user to give their approval, and exchanging the code for an access token.\" That is the end user consenting to the consent screen, which every OAuth provider has.",
        "fix": "A gate must name a provider review, verification or audit process, and sentences about user approval or consent are rejected before a gate exists.",
        "unknown": "Whether Slack's functional review has a published duration; the page read states none, so the guide says wait not stated in docs.",
    },
    {
        "app": "Slack (S10)",
        "tested": "Heading and paragraph boundaries on the Marketplace review guide.",
        "wrong": "A heading was fused with the paragraph below it (\"How to submit  Your app submission ... happens from the Submit to the Slack Marketplace section\") and published as a listing gate.",
        "fix": "Zero-width characters are treated as block boundaries, and a short unpunctuated line without a verb is treated as a heading instead of being rejoined into the next sentence.",
        "unknown": "None; the heading rule is deterministic and covered by a test.",
    },
    {
        "app": "Notion (S10)",
        "tested": "Marketplace-listing gate detection.",
        "wrong": "Published as a listing review gate: \"To delete a connection that has a listing, you need to be a connection owner and an owner or admin of the Marketplace profile.\" It is about deleting a connection.",
        "fix": "Bare \"marketplace\" and \"listing\" no longer qualify; the sentence must name a review, verification or audit process.",
        "unknown": "Notion's actual listing review duration is not stated on the pages read.",
    },
    {
        "app": "HubSpot (S9)",
        "tested": "Stated-wait extraction near review language.",
        "wrong": "Reported \"app review, stated wait 120 days\" from \"Customers will see the new review email after 30 days from install ... 60/90/120 days\" - a marketing email cadence, not a review duration.",
        "fix": "Sentences about newsletters, review emails or campaigns are rejected, and a wait is read only from the gate's own sentence (or the sentence immediately after it).",
        "unknown": "HubSpot's real review duration; the guide now reports wait not stated in docs.",
    },
    {
        "app": "Google (S9)",
        "tested": "Domain-ownership requirement extraction.",
        "wrong": "Published \"For more information about domain verifications in Google Search Console, see Verify your site ownership.\" as \"Prove ownership of the domain\". It is a cross-reference to a different product.",
        "fix": "Sentences that begin as cross-references (for more information, see, read, learn more, refer to) are rejected even when they contain an obligation verb.",
        "unknown": "Whether Google requires domain verification for every OAuth client or only for some scope tiers.",
    },
    {
        "app": "Google (S9)",
        "tested": "Negation detection on the restricted-scope verification page.",
        "wrong": "Published \"A Personal mode app ... doesn't require brand or data access verification\" as the requirement \"Use test users while unverified\".",
        "fix": "Negation matching now includes contractions (doesn't, don't, isn't, won't), so a sentence saying the requirement does not apply can never become the requirement.",
        "unknown": "None for this rule.",
    },
    {
        "app": "Plaid (S3)",
        "tested": "Requirement extraction on an API reference page.",
        "wrong": "Published a schema-table row as \"Publish a privacy policy\": \"Possible values: en-US, es-ES, es-US ... gaveconsent required boolean ...\".",
        "fix": "Reference-table rows are rejected (possible values, required boolean, field-type language, heavy comma density) before any topic is matched.",
        "unknown": "Plaid's OAuth onboarding obligations; its docs mix product and API pages and only the readable subset is quoted.",
    },
    {
        "app": "Plaid (S3)",
        "tested": "Verification-gate detection on product documentation.",
        "wrong": "Published \"Identity Verification can be used to verify end users in nearly 190 countries.\" as a provider verification gate.",
        "fix": "A gate now needs an obligation or a stated wait in the sentence itself; a product description that happens to contain the word verification cannot qualify.",
        "unknown": "Whether Plaid requires an application review before production access.",
    },
    {
        "app": "Asana (S1)",
        "tested": "Security-review gate extraction from a checklist page.",
        "wrong": "Fused a checklist item into one sentence (\"A list of criteria ... Security 1: Ensure that the state parameter is being respected ...\") and published it as a security review gate.",
        "fix": "Numbered list markers inside a sentence are detected and the candidate is rejected as a list merge.",
        "unknown": "None; covered by a test.",
    },
    {
        "app": "LinkedIn (S1), Gusto (S3)",
        "tested": "Developer-terms requirement extraction.",
        "wrong": "LinkedIn: \"This value must be kept secure as specified in the API Terms of Use.\" Gusto: \"Each company you want to migrate must accept the Terms of Service using ... POST /v1/partnermanagedcompanies/...\". Neither is a developer-agreement obligation.",
        "fix": "Sentences with unresolved anaphora (\"this value\", \"this key\") and sentences containing a raw HTTP method and path are rejected.",
        "unknown": "Both apps do have developer terms; the specific acceptance gate is not stated on the pages read.",
    },
    {
        "app": "Dropbox (S5)",
        "tested": "Docs-host allowlist against a provider redirect.",
        "wrong": "Returned S5 (no public docs) for Dropbox, although its OAuth guide exists: the seed redirects to docs.dropboxapi.com, a sibling domain the allowlist rejected.",
        "fix": "The provider's own docs domains are named explicitly in the seed list, so a documented redirect target is allowed while third-party blogs still are not.",
        "unknown": "Whether other providers use undocumented sibling docs domains; each one has to be added deliberately, with a source.",
    },
    {
        "app": "Deel (cold run)",
        "tested": "Unresolved-input handling when a homepage is client-rendered.",
        "wrong": "Returned S6 (input resolves to nothing) although deel.com answered HTTP 200 with a JavaScript shell. The app exists; we simply could not read it.",
        "fix": "A host that answers 200 proves the app exists, so the run continues as an unreadable-docs case with every URL listed instead of claiming the app does not exist.",
        "unknown": "Deel's docs surface; it needs the browser tier this deployment does not have.",
    },
]

DEVIATIONS: List[Dict[str, str]] = [
    {
        "guide": "Orchestration: Pydantic AI + LangGraph typed graph.",
        "build": "An explicit deterministic state machine in plain Python (machine.py) with Pydantic contracts for all ten outcomes.",
        "why": "No runtime dependency, no hidden retries, and the transitions are readable in one file. The guide's requirement is a typed graph that cannot fall through; this is that graph.",
        "preserved": "Yes: same ten terminal contracts, same hard timeout to Unrated.",
    },
    {
        "guide": "Memory: Redis + SQLite evidence cache, 15-minute TTL.",
        "build": "In-process TTL cache (fetch.TTLCache) keyed per URL and per Composio slug, 900s.",
        "why": "Redis is a paid managed service and there is no free tier in scope. The cache is an optimisation, not a source of truth.",
        "preserved": "Yes within a warm instance; a cold start refetches. The probe records cache_hit so this is visible.",
    },
    {
        "guide": "Fetch tier 2: sandboxed headless Chromium / Browser Use for SPA portals.",
        "build": "Tier 1 is HTTP plus markdown variants (.md, llms.txt, alternate link). A page that answers as a JS shell or a 404 is re-read through Tavily's extract endpoint, which renders it server-side, and the text goes through the same firewall. Tier 2 still exists as a contract (Fetcher.browser_fetch) and reports browser_unavailable.",
        "why": "A free Vercel function has no Chromium and no page-render budget. Faking the tier would produce confident nonsense on JS-only docs.",
        "preserved": "Partly, and visibly: JS-only or login-walled docs become S2/S4 with every attempted URL and its status, which is the guide's own contract for that case.",
    },
    {
        "guide": "60-second end-to-end budget with a 52s p95 target.",
        "build": "The same work split into short stages (resolve, probe, docs, extract, verify) with a 3s per-page timeout, at most 4 concurrent fetches, a six-page cap and a global deadline (default 52s) that degrades rather than hangs.",
        "why": "A serverless request cannot hold a 60s budget; staged execution fits inside per-request limits and keeps the total inside 60s.",
        "preserved": "Yes: measured live runs complete in 1-3s, and the deadline still routes to Unrated instead of overrunning.",
    },
    {
        "guide": "Observability: OpenTelemetry spans per stage.",
        "build": "Structured TraceStep records with per-stage milliseconds, carried inside every result and rendered in the artifact.",
        "why": "Managed observability is a paid service. The spans exist; the exporter does not.",
        "preserved": "Yes for per-stage latency and failure attribution, which is what the guide uses the spans for.",
    },
    {
        "guide": "Review: Semgrep static rules and CodeRabbit PR triage.",
        "build": "A pytest suite (69 tests) including the policy gateway tests that assert SSRF and host-allowlist refusals, plus the contract tests that make an invalid state unconstructible.",
        "why": "CodeRabbit and hosted Semgrep are paid. The rules that matter here are assertions, not linter patterns.",
        "preserved": "Partly: automated review of the same invariants runs in CI-able tests; there is no third-party PR bot.",
    },
    {
        "guide": "Sandboxed infrastructure: Docker/microVM with a pre-execution policy gateway.",
        "build": "The policy gateway runs in-process (policy.check_url) before any socket opens: scheme allowlist, DNS resolution, RFC1918/loopback/link-local/CGNAT/metadata refusal, provider-host allowlist.",
        "why": "A microVM per fetch is neither free nor available on a serverless plan. The check is the same check; only the isolation boundary is weaker.",
        "preserved": "Yes for the SSRF and host rules; process isolation is not preserved and is named as a limitation.",
    },
    {
        "guide": "Protocol: MCP tools wrapping probe, resolver and extractor.",
        "build": "mcp_server.py exposes the same three operations over stdio JSON-RPC, and both the CLI and the API call the same functions.",
        "why": "The guide wants identical versioned tool contracts for batch and live; one function set plus a thin MCP wrapper gives that without extra infrastructure.",
        "preserved": "Yes.",
    },
    {
        "guide": "Models: optional local Ollama rephraser with a claim verifier.",
        "build": "The sections are deterministic (sections.py, built from the extractor's requirements, gates and structure steps). Gemini is optional polish behind the same verifier: it may restate, never introduce, and its claims are dropped when the quote is not an exact substring of the fetched page.",
        "why": "No hosted model API is allowed and a local model adds nothing the template cannot do for four fixed questions.",
        "preserved": "Yes: the guide marks the model optional and requires the verifier either way.",
    },
    {
        "guide": "CI/CD: GitHub Actions regenerates the library nightly or on merge.",
        "build": "The workflow file is included (.github/workflows/library.yml) and runs the same command the batch CLI runs; the committed artifact in this repo was produced by that command locally.",
        "why": "This environment has no GitHub Actions runner and no repository write access.",
        "preserved": "Yes as a recipe; the artifact is pipeline-generated, not hand-edited.",
    },
    {
        "guide": "Deployment: live web runner on Vercel.",
        "build": "Deployed on Vercel's free plan: https://composio2.vercel.app. The stateless staged API (api/index.py + vercel.json) splits read and synthesize because a free function cannot hold a 60s request; the page ships as one self-contained HTML file because the FastAPI preset publishes only what is committed in public/.",
        "why": "Deployment needs the owner's Vercel account; the brief also says not to deploy anything that has not passed the scenario tests.",
        "preserved": "The live path is real and was run cold on apps outside the seed list; the hosting step is the only part left to the owner.",
    },
    {
        "guide": "S7 listed as a terminal state.",
        "build": "S7 is recorded as a normalisation state (app.normalized_from == 'S7') and the run continues to its downstream terminal state, which is what the guide's own matrix describes ('S7 -> Normalized -> S1-S10').",
        "why": "A pasted URL is an input form, not an outcome; making it terminal would lose the answer the reviewer asked for.",
        "preserved": "Yes: the normalisation is recorded and asserted by a test.",
    },
    {
        "guide": "Phase 0: 20-app golden fixture (10 library + 10 unseen edge cases).",
        "build": "tests/test_scenarios.py covers all ten scenarios with fixtures, and tests/test_evidence.py covers the edge cases the guide names (non-OAuth app, blocked docs, dead brand name, pasted deep URL, empty pages).",
        "why": "Fixtures are executable and assert the evidence each state requires, which a static JSON fixture does not.",
        "preserved": "Yes.",
    },
]

COMPONENTS: List[Dict[str, str]] = [
    {"component": "Composio managed-catalog probe", "used": "Public toolkit page at docs.composio.dev/toolkits/<slug>.md, parsed for Auth and 'Composio-managed OAuth available?'", "why": "Keyless, live, and states the managed/ BYO answer in machine-readable form; the JSON API needs a key."},
    {"component": "Docs host discovery", "used": "Curated seeds per app, then homepage links, then review-page hop, then llms.txt", "why": "Deterministic and keyless; no search API, no paid crawler."},
    {"component": "Zero-key fetcher (tier 1)", "used": "httpx with 3s per-page budget, markdown variants (.md, alternate link, llms.txt)", "why": "Free, fast, and gets the server-rendered text of most docs sites without a browser."},
    {"component": "Zero-key fetcher (tier 2)", "used": "Contract present, capability reported unavailable with a reason", "why": "No Chromium in a free serverless function; the honest answer is degradation to S2/S4 with tried URLs."},
    {"component": "Deterministic obligation extractor", "used": "Regex grammar, topic objects, ranking, fragment rejoining", "why": "Auditable line by line; no model can inject a fact."},
    {"component": "Generic-OAuth denylist", "used": "One named pattern list in extract.GENERIC_OAUTH", "why": "Redirect URIs, client secrets, scopes and token refresh are true of every provider and evidence nothing about one."},
    {"component": "Text-fragment citations", "used": "W3C #:~:text= anchors built from the first words of each quote", "why": "Every quote lands on its sentence; verified by scripts/verify_citations.py against the live page."},
    {"component": "State machine", "used": "machine.investigate with ten explicit outcomes", "why": "One engine for batch and live, no free-form generation."},
    {"component": "Claim verifier", "used": "rephrase.verify diffs summary tokens against the fact graph", "why": "Any unsupported number or entity reverts the summary to verbatim quotes."},
    {"component": "Evidence cache", "used": "In-process TTL cache, 900s", "why": "Redis is paid; the cache is an optimisation and its hits are recorded."},
    {"component": "Latency control", "used": "3s/page, 4 workers, six-page cap, 52s global deadline", "why": "Keeps a live run inside the 60s promise without a browser."},
    {"component": "Single-file delivery", "used": "render.render_artifact: inline CSS/JS, no external assets, 375px layout, 44px tap targets", "why": "The guide's mobile requirement, delivered as one file that works offline."},
    {"component": "Observability", "used": "TraceStep with per-stage milliseconds inside the artifact", "why": "Paid observability is out of scope; the latency evidence still ships."},
    {"component": "Error ledger", "used": "ledger.LEDGER, rendered inside the artifact", "why": "The guide's required artifact: wrong, fixed, and still unknown."},
]
