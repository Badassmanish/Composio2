# Composio OAuth Compass

A working answer to the APM Integrations take-home: **given any app that supports OAuth, tell a developer how hard it is to get an OAuth app ready, how long the approval actually takes, what will block them, and which parts an agent can do for them.**

- Live app: <https://composio2.vercel.app>
- Library of 29 apps, built by running the pipeline in this repo, not typed by hand
- Every factual field carries either a live HTTP probe result or a quoted sentence from the provider's own docs
- Works with **no API keys at all**. Keys only add prose polish.

---

## The problem this solves

An agent builder needs their users to connect an app. Before they launch they may have to register an OAuth app with the provider and get it approved. The real questions are not "how do I do OAuth" — they are:

1. Do I need to register an app at all, or does Composio already provide a managed one?
2. How much work is this, and is there a review wait I have to plan a launch around?
3. What exactly will the provider require, and what will get me rejected?
4. What can an agent do for me, and where do I have to take over?

Most OAuth documentation answers none of these, because it is written per provider and assumes you already chose that provider. This app answers them per app, with the evidence attached.

## What it does

**Library.** 29 apps (24 Easy, 5 Medium) spanning instant dev-mode setups (GitHub, Linear, Notion) to review-gated ones (Slack, Google, Facebook, Jira, Shopify). Each guide carries a 1–5 difficulty score with its reasons, an estimated hands-on setup time, the longest documented approval wait, requirements with quotes, review gates with quotes, known blockers, an agent-versus-human split, and a table of what was read.

**Scope.** 100 apps is the eventual target the brief sets. This submission ships 29 as the prototype scope the brief allows, and the live path covers any app beyond them on demand, including ones nobody picked in advance.

**Live generation.** Type any app name or docs URL and the agent runs in front of you:
1. `resolve` — checks Composio's own toolkit page for the app, then finds the provider's developer docs
2. `collect` — fetches those pages and keeps the text it will quote
3. `probe` — calls the provider's OAuth discovery document and its authorize endpoint with an unregistered `client_id`, and records the HTTP status and error
4. `synthesize` — extracts requirements and gates with quotes, scores difficulty, and (only if a Gemini key is set) rewrites two prose fields using nothing but the extracted evidence

Each stage is a separate request, so the browser shows the agent working and no single request can time out.

## Key decisions

**Evidence before prose.** The extractor is deterministic regex and keyword-window work over fetched text. A language model is optional and only ever rephrases fields that already exist; it cannot introduce a fact. This is the direct answer to the brief's ask for "sound judgment about evidence" — a guide whose numbers came from a model's memory cannot be audited.

**Probe, don't trust.** "This provider supports OAuth 2.0" is a claim. Calling its authorize endpoint with a fake client and getting `invalid_client` back is evidence. Probes record the URL, status, error and timestamp. A probe never creates an app, authorises a user, or touches an account: the rejection happens before any state exists. For apps in the library we start from a known endpoint as a *hypothesis*, and if it has moved the probe reports a dead URL rather than quietly believing the hint.

**Live Composio lookup, no stored catalog.** The first question a developer has is whether they need to register anything. We read that app's page on `docs.composio.dev` at request time. There is no `composio_catalog.json` to go stale, and no hand-counted total to defend. The counts on the home screen are computed from the guides the API just returned, and the toolkit-page count is counted from Composio's own index with a timestamp and a link.

**Keyless by default.** Retrieval uses curated docs seeds, then a crawl of the provider's own developer links, then the provider's `llms.txt` index when it publishes one. Tavily is used if a key is present, never required. Generation produces a complete guide with no LLM: the model pass only tightens wording.

**Separate setup effort from approval wait.** A 30-minute form can still cost six weeks of review. They are different numbers on purpose, because they consume different things: engineering time versus launch schedule.

## How difficulty is scored

Starting at 1, add one for each of: six or more stated requirements, a review or verification gate, a business-verification or security-audit requirement, a documented wait of 14+ days. Capped at 5. 1–2 Easy, 3 Medium, 4–5 Hard. Every point is listed in the UI as a reason, so a reader can disagree with the number and see exactly where it came from.

## What was verified, and what was not

- **Verified by live probe:** the OAuth endpoint of 25 of the 29 library apps answered a request during the build, with the status recorded in each guide.
- **Verified by fetching:** every requirement and gate quote was read out of the provider's own documentation page at build time, with the URL stored next to the quote.
- **Not verified:** no OAuth app was registered, no consent screen completed, no review submitted. `tested_live` is `false` on every guide and the UI says "console test pending" because that is the truth. Setup time is an estimate from the number of requirements found, and every guide says so in its own uncertainties.
- **Excluded rather than faked:** QuickBooks and Xero serve their developer docs client-side only and returned no readable text. They are not in the library, because a guide written from memory is worse than a missing guide.

See [`docs/VERIFICATION_LOG.md`](docs/VERIFICATION_LOG.md) for the sample check the brief asks for: what the first automated pass got wrong, what I corrected, and what remains unverifiable without a real console session.

## Running it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --reload      # http://127.0.0.1:8000
```

Optional keys (neither is required):

```bash
export GEMINI_API_KEY=...   # prose polish only
export TAVILY_API_KEY=...   # docs discovery when a curated seed does not exist
```

Rebuild the library by running the pipeline over the app list:

```bash
python -m backend.build_library                # all apps
python -m backend.build_library zendesk figma  # specific apps
python -m backend.build_library --merge asana  # add or refresh without dropping the rest
```

Tests:

```bash
pytest -q
```

## API

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | guide count, whether keys are present, Composio index count and when it was counted |
| `GET /api/guides` | the library, optionally `?difficulty=Easy|Medium|Hard` |
| `GET /api/guides/{id}` | one guide with its evidence |
| `GET /api/catalog/{slug}` | live Composio managed-versus-BYO lookup for any app |
| `POST /api/investigate` | one-shot generation for an app name or docs URL |
| `POST /api/investigate/{resolve,collect,probe,synthesize}` | the same pipeline, stage by stage, for the live trace |

## Limitations

- Setup-time estimates are derived from requirement counts, not measured on a real registration.
- Approval waits are whatever the provider's docs state near review language; several providers state no number, and those guides say "wait not stated" rather than inventing one.
- The docs crawler reads HTML. Providers that render documentation entirely in JavaScript cannot be read, and the guide says so instead of filling the gap.
- Reviews and audits change; every guide records when its sources were fetched, and the library is meant to be rebuilt rather than edited.
- The live agent is strongest on apps with a public developer docs site. For a private or very new app it may find nothing, and it will say that rather than guess.

## Layout

```
backend/
  catalog.py        live Composio managed-OAuth lookup (no key)
  retrieval.py      docs discovery + fetch (no key; Tavily optional)
  probe.py          OAuth discovery + authorize endpoint probes
  extract.py        deterministic evidence extraction and scoring
  pipeline.py       resolve -> collect -> probe -> synthesize
  build_library.py  runs the pipeline over the app list to build the library
  schemas.py        Pydantic contract, evidence-first
  data/             the generated library
frontend/
  index.html        UI shell
  app.js            library, investigator and decisions tabs
  evidence.js       evidence panel, live KPI counts, shareable guide links
tests/              contract, extraction and endpoint tests
```
