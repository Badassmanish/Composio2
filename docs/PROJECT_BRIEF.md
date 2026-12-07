# Composio OAuth Compass — Master Project Brief & Technical Specification

> **IDE Usage:** Save this file as `docs/PROJECT_BRIEF.md` in your repository root and reference it as `@docs/PROJECT_BRIEF.md` across all modular build prompts. It serves as the single source of truth for architecture, Pydantic v2 data contracts, REST endpoints, agent orchestration, and acceptance criteria.

| Field | Specification |
| :--- | :--- |
| **Project Name** | **Composio OAuth Compass** (Developer OAuth Setup & Approval Intelligence Platform) |
| **Assignment** | Composio APM Integrations Take-Home Assignment |
| **Target Stack** | Python 3.11+ · FastAPI · Pydantic v2 · Tavily Search API · Gemini/OpenAI Structured Outputs · Tailwind CSS + Vanilla JS (or Next.js) · Vercel / GitHub |
| **Composio Context** | 139 Composio-managed OAuth toolkits vs. 548 Bring-Your-Own (BYO) OAuth toolkits; standard callback URI: `https://backend.composio.dev/api/v1/auth-apps/add` |

## 1. Executive Brief & Target Outcome

**Problem Statement:** Developers building AI agents need end users to connect external SaaS apps via OAuth 2.0. Today, they piece together fragmented provider documentation and cannot tell upfront whether OAuth registration takes 10 minutes or 10 weeks, whether Composio already manages the OAuth app for them, or what review gates (marketplace audits, CASA security assessments, immutable scope locks) will block launch.

**Target Product Outcome:** Deliver a live, shareable web application and public source repository demonstrating a blueprint for a 100-app OAuth library. A developer—or an evaluator testing the app cold without explanation—must be able to:

1. **Assess friction in 15 seconds:** Immediately see *Setup Effort* (minutes/hours) separated from *Approval Wait Time* (days/weeks), plus whether Composio Managed Auth eliminates the need to register an app.
2. **Understand Agent vs. Human boundaries:** Clearly see which setup steps an AI agent automates (scope extraction, manifest generation, callback config) versus where the developer must take over (2FA console logins, Super Admin roles, CASA labs).
3. **Investigate any unfamiliar app live:** Submit any app name or developer docs URL outside the 6-app verified library and watch a real research agent crawl official docs, check Composio's managed auth catalog, and output a structured, shareable Markdown guide.
4. **Trust the evidence:** Distinguish strictly between verified December 2026 facts (with official doc URLs and hands-on console test badges) and uncertain/unverified items marked `[Needs Live Verification]`.

## 2. Target Repository Structure

```text
composio-oauth-compass/
├── .cursorrules                  # Global IDE persona & security guardrails
├── docs/
│   └── PROJECT_BRIEF.md          # This master specification file
├── prompts/                      # Reusable modular prompt "skill" files
│   ├── system_persona.md         # Role, developer-first tone, honesty rules
│   ├── oauth_guardrails.md       # Non-negotiable evidence & secret rules
│   └── investigator_prompt.md    # Structured research prompt for live LLM agent
├── backend/
│   ├── schemas.py                # Pydantic v2 contract for every OAuth guide
│   ├── sync_composio.py          # Syncs live Managed vs. BYO toolkit status
│   ├── data/
│   │   ├── composio_catalog.json # Synced Composio toolkit lookup table
│   │   └── verified_guides.json  # 6 verified Dec 2026 provider guides
│   ├── agent_researcher.py       # Live web search + LLM structured extractor
│   └── main.py                   # FastAPI server exposing /api/* endpoints
├── frontend/
│   ├── index.html                # Responsive 3-tab UI shell
│   └── app.js                    # Library, Live Investigator, checklists & export
├── tests/
│   ├── test_schemas.py           # Pydantic contract unit tests
│   └── test_verified_data.py     # Validates all 6 verified JSON guides
├── vercel.json                   # Unified deployment config (API + static UI)
└── README.md                     # Live demo link, setup, decisions & test log
```

## 3. Data Contracts (`backend/schemas.py`)

All backend endpoints, static JSON files, and LLM Structured Outputs must conform strictly to these Pydantic v2 models:

```python
from typing import Literal
from pydantic import BaseModel, HttpUrl

class SourceLink(BaseModel):
    title: str
    url: HttpUrl

class BlockerTemplate(BaseModel):
    title: str                                      # e.g., "Slack App Manifest (YAML)"
    format: Literal["yaml", "markdown", "text"]
    content: str                                    # Ready-to-copy artifact

class OAuthGuide(BaseModel):
    id: str                                         # URL-safe slug (e.g., "slack", "live-zendesk")
    name: str
    category: str
    difficulty: Literal["Easy", "Medium", "Hard"]
    setup_time: str                                 # e.g., "~40 mins"
    setup_hours: float                              # Numeric for Chart.js plotting
    approval_wait: str                              # e.g., "Up to 10 weeks (Marketplace)"
    approval_days: int                              # Max days for Chart.js plotting
    managed_auth_status: str                        # From composio_catalog.json
    composio_decision: str                          # Managed vs. BYO recommendation
    gotcha_2026: str                                # Critical breaking changes / blockers
    agent_can_do: list[str]                         # Automated agent tasks
    human_must_do: list[str]                        # Human-only handoff steps
    steps: list[str]                                # Sequential interactive checklist items
    verified_facts: list[str]
    uncertainties: list[str]                        # Explicitly tagged [Needs Live Verification]
    tested_live: bool = False                       # True only after hands-on console registration
    sources: list[SourceLink]
    templates: list[BlockerTemplate] = []

class InvestigateRequest(BaseModel):
    query: str                                      # App name or developer docs URL
    use_case: Literal["b2b", "internal", "triggers"] = "b2b"
```

## 4. REST API Specification (`backend/main.py`)

| Endpoint | Request Payload | Response (HTTP 200) | Error & Timeout Rules |
| :--- | :--- | :--- | :--- |
| `GET /api/guides` | Optional query: `?difficulty=Hard` | `list[OAuthGuide]` (6 verified guides) | 500 if JSON file is corrupt |
| `POST /api/investigate` | `{"query": str, "use_case": "b2b"\|"internal"\|"triggers"}` | `{"trace": list[str], "guide": OAuthGuide, "mode": "live"\|"fallback"}` | 15s external timeout; 422 on empty query; graceful fallback if API key missing |
| `GET /api/catalog/{slug}` | Path param: toolkit slug | `{"slug": str, "managed_oauth": bool, "schemes": list[str]}` | 404 returns `managed_oauth: null` |
| `GET /api/health` | None | `{"status": "ok", "verified_count": 6, "live_llm_enabled": bool}` | Always 200 |

## 5. Live Research Agent & Modular Prompt Pipeline (`backend/agent_researcher.py`)

Compose three versioned prompt files (`prompts/system_persona.md`, `prompts/oauth_guardrails.md`, `prompts/investigator_prompt.md`) and execute a deterministic 4-stage pipeline:

1. **Stage 1 — Composio Catalog Lookup:** Query `backend/data/composio_catalog.json` (synced via `composio.toolkits.list()`) to check whether OAuth2 appears in `composio_managed_auth_schemes`.
2. **Stage 2 — Live Documentation Retrieval:** If `query` is a URL, fetch and sanitize HTML directly (15s timeout); otherwise run a targeted search (Tavily API via `TAVILY_API_KEY`) for `"<app>" OAuth 2.0 developer app registration review scopes` and collect the top 3 official developer doc snippets.
3. **Stage 3 — Structured LLM Synthesis:** Inject retrieved snippets and catalog status into the modular prompt and invoke Gemini or OpenAI with **Structured Outputs** bound to `OAuthGuide`. Guardrail rule: any fact not present in retrieved snippets must be placed in `uncertainties` prefixed with `[Needs Live Verification]`.
4. **Stage 4 — Validation & Graceful Fallback:** Validate with `OAuthGuide.model_validate()`. If API keys are absent or external calls time out, return a clearly labeled heuristic blueprint (`mode: "fallback"`) instead of crashing.

## 6. Six Verified December 2026 Provider Baselines

| Provider | Difficulty | Setup Effort | Approval Wait | Critical Verified 2026 Fact |
| :--- | :--- | :--- | :--- | :--- |
| **GitHub** | Easy | ~10 mins | None (Instant) | Starting **Jan 5, 2027**, newly registered GitHub & OAuth apps on GitHub.com only support expiring user access tokens. |
| **Linear** | Easy | ~15 mins | Instant (Optional Directory) | Migrated to refresh tokens on **Apr 1, 2026**; auth-code tokens expire in 24h while `actor=app` lasts 30 days (no refresh token). |
| **Notion** | Medium | ~25 mins | Instant (Unlisted) / Security Review | Installation scope (*Any workspace* vs. selected) is **immutable after creation**; Marketplace listing requires security review. |
| **Slack** | Medium | ~40 mins | Up to 10 business days + up to 10 weeks | Composio's **Standard** managed app lacks 4 message triggers; **Legacy** has all triggers at lower rate limits. Include copyable App Manifest YAML template. |
| **HubSpot** | Hard | ~60 mins | Allowlist Instant / Ecosystem Review | **Legacy public apps sunsetted June 23, 2026**; requires latest Developer Platform + Super Admin 7-tab Marketplace wizard. |
| **Google / Gmail** | Hard | ~3 hours | 4–6+ weeks + Annual CASA Audit | Restricted scopes require Trust & Safety review + annual **CASA (AL1/AL2)** OWASP ASVS Letter of Validation (LOV). Include scope justification & 5-point YouTube demo script template. |

## 7. Frontend UI/UX Requirements (`frontend/index.html`, `frontend/app.js`)

- **3-Tab Responsive Layout:** `Library`, `Live Agent Investigator`, and `Verification & Decisions` with clean mobile/desktop adaptation and zero horizontal scroll.
- **Library Tab:** Top KPI strip (`687` Composio toolkits: `139` Managed / `548` BYO), Chart.js bar chart comparing Setup Effort vs. Approval Wait Days, live search + Difficulty filter pills, and Master-Detail split panel.
- **Guide Detail Panel:** Setup vs. Approval cards, Composio Managed vs. BYO box, Critical 2026 Nuances, Agent-vs-Human two-column split, persistent `localStorage` checklist (wrapped in `try/catch`) with progress bar, one-click Copy Redirect URI (`https://backend.composio.dev/api/v1/auth-apps/add`), Blocker Templates accordion, and Copy/Download `.md` buttons.
- **Live Agent Investigator Tab:** App Name/URL input, Use Case dropdown (`b2b`, `internal`, `triggers`), quick-try chips (`Figma`, `Salesforce`, `Jira`, `Discord`, `Zendesk`), terminal trace panel, and identical `OAuthGuide` renderer.

## 8. Security, Testing & Definition of Done

| Category | Mandatory Requirement | Verification Method |
| :--- | :--- | :--- |
| **Security & Secrets** | Zero API keys, OAuth client secrets, or `.env` files committed to Git. All keys loaded via environment variables. | `git status` + secret scan across tracked files |
| **Automated Tests** | All 6 verified guides validate against Pydantic `OAuthGuide`; `/api/investigate` returns HTTP 200 in live & fallback modes. | `pytest tests/` passes 100% |
| **Hands-On Evidence** | At least 2–3 free test OAuth apps attempted (GitHub, Notion, Slack) with firsthand UI friction logged in README and `tested_live: true`. | Verification Log & UI badge inspection |
| **Live Deployment** | Public GitHub repo + live deployed URL (Vercel/Netlify) tested in an Incognito window with an unfamiliar app (e.g., Zendesk). | Incognito end-to-end smoke test |

## 9. Grounded Official References

- Composio APM Integrations Assignment: [https://composio.notion.site/APM-Integrations-Take-home-Assignment-3f9f261a6dfe81489ee5e3643151f9d6](https://composio.notion.site/APM-Integrations-Take-home-Assignment-3f9f261a6dfe81489ee5e3643151f9d6)
- Composio Managed OAuth Apps: [https://docs.composio.dev/toolkits/managed-auth](https://docs.composio.dev/toolkits/managed-auth)
- GitHub OAuth Apps: [https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app)
- Linear OAuth 2.0 Authentication: [https://linear.app/developers/oauth-2-0-authentication](https://linear.app/developers/oauth-2-0-authentication)
- Notion Public Integrations: [https://developers.notion.com/guides/connections-and-tokens/public-integrations/overview](https://developers.notion.com/guides/connections-and-tokens/public-integrations/overview)
- Slack Marketplace Review Process: [https://docs.slack.dev/slack-marketplace/slack-marketplace-review-guide](https://docs.slack.dev/slack-marketplace/slack-marketplace-review-guide)
- HubSpot Legacy Public Apps Sunset: [https://developers.hubspot.com/docs/apps/legacy-apps/public-apps/overview](https://developers.hubspot.com/docs/apps/legacy-apps/public-apps/overview)
- Google Restricted Scope Verification & CASA: [https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification) and [https://support.google.com/cloud/answer/13465431?hl=en](https://support.google.com/cloud/answer/13465431?hl=en)
