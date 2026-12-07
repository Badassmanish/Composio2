# Composio OAuth Compass

> **Developer OAuth Setup & Approval Intelligence Platform** — assess OAuth 2.0 setup effort, external review wait times, Composio Managed vs. BYO trade-offs, and Agent-vs-Human handoffs in 15 seconds.

## Live Demo & Deployment

- **Local Verified URL:** `http://127.0.0.1:8000` (FastAPI API + Static Frontend served under one origin)
- **Production Deployment (Vercel):** Configured via [`vercel.json`](vercel.json) so `/api/*` routes to `backend/main.py` and `/` serves `frontend/`. Set `TAVILY_API_KEY`, `GEMINI_API_KEY` (or `OPENAI_API_KEY`), and `COMPOSIO_API_KEY` in Vercel Project Environment Variables, then run `vercel --prod`.

## 3-Command Local Setup

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
python3 backend/sync_composio.py --fallback
uvicorn backend.main:app --reload
```

Open `http://localhost:8000` in your browser. To enable live web search and LLM synthesis instead of heuristic fallback mode, export `TAVILY_API_KEY` and `GEMINI_API_KEY` (or `OPENAI_API_KEY`) in a local `.env` file (see [`.env.example`](.env.example)).

## Key Product Decisions

1. **Setup Effort vs. Approval Wait Split:** Hands-on developer registration (`setup_hours`, e.g., `~40 mins`) is separated from external review latency (`approval_days`, e.g., Slack's up to 10 weeks or Google's 4–6+ weeks + annual CASA LOV audit).
2. **Composio Managed-First Triage:** Every lookup checks [`backend/data/composio_catalog.json`](backend/data/composio_catalog.json) (139 Managed vs. 548 BYO across 687 toolkits) before recommending BYO app creation, surfacing trade-offs like Slack's Standard vs. Legacy managed apps.
3. **Strict Agent-vs-Human Handoff:** Each guide separates automatable tasks (scope mapping, YAML manifests, callback URI `https://backend.composio.dev/api/v1/auth-apps/add`) from human-only steps (2FA logins, Super Admin roles, CASA labs).
4. **Contract-First Honesty:** Both the 6 verified December 2026 guides and live `/api/investigate` outputs share one Pydantic v2 contract (`OAuthGuide` in [`backend/schemas.py`](backend/schemas.py)). Any unverified SLA or heuristic field is tagged `[Needs Live Verification]`.

## Verification Log

- **Automated Test Suite (`pytest tests/`):** Verified all 8 tests pass — Pydantic schema validation (`tests/test_schemas.py`), 6-guide baseline validation (`tests/test_verified_data.py`), and FastAPI endpoint tests for `/api/health`, `/api/guides`, `/api/catalog/{slug}`, and `/api/investigate` (`tests/test_api.py`).
- **Localhost Browser Audit (`http://127.0.0.1:8000`):** Verified Chart.js Setup vs. Approval chart rendering, difficulty/search filtering, `localStorage` checklist persistence across reload, Markdown `.md` export, Slack/Google Blocker Template clipboard copy, Live Investigator 4-stage trace + Zendesk/Figma rendering, Verification & Decisions audit table, and zero console errors on desktop (`1280x800`) and mobile (`375x812`).
- **Hands-On Console Test Status (`tested_live`):** All 6 baseline guides are grounded in official December 2026 provider documentation (`sources`), while `tested_live` remains `false` in [`backend/data/verified_guides.json`](backend/data/verified_guides.json) pending interactive 2FA developer console registration for:
  - **GitHub:** Register test OAuth App (`https://backend.composio.dev/api/v1/auth-apps/add`) and confirm expiring user token settings ahead of the Jan 5, 2027 mandate.
  - **Notion:** Create Public Integration, verify immutable installation scope setting before save, and test workspace consent redirect.
  - **Slack:** Import the Slack App Manifest YAML at `api.slack.com/apps` and verify Public Distribution checklist behavior.
  *(Flip `tested_live: true` per provider after logging firsthand console notes.)*

## Known Limitations & 100-App Scaling Plan

- **Offline / Missing-Key Mode:** Without `TAVILY_API_KEY` and `GEMINI_API_KEY`/`OPENAI_API_KEY`, `/api/investigate` gracefully returns a heuristic `OAuthGuide` (`mode: "fallback"`) tagged `[Needs Live Verification]` rather than live-crawled doc synthesis.
- **100-App Scaling Plan:**
  1. Run `backend/sync_composio.py` with live `COMPOSIO_API_KEY` on a weekly cron to keep all 687+ Composio toolkits indexed.
  2. Batch-run `investigate_app()` across the top 100 BYO SaaS apps using `TAVILY_API_KEY` + Gemini Structured Outputs to pre-populate candidate guides.
  3. Gate every PR adding guides via `pytest tests/test_verified_data.py` and schedule periodic doc-link drift checks against `sources`.
