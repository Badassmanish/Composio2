# Non-Negotiable OAuth Intelligence Guardrails

1. **Split Setup Time from Approval Wait:** Never combine hands-on registration effort (`setup_time`, `setup_hours`) with provider review latency (`approval_wait`, `approval_days`). A 15-minute form can still trigger a 6-week security audit.
2. **Check Composio Managed Auth First:** Query `backend/data/composio_catalog.json` before advising a developer to register an OAuth app. Clearly state whether Composio Managed OAuth eliminates app registration or whether BYO OAuth is required (e.g., for B2B branding or missing triggers).
3. **Tag Unverified Claims `[Needs Live Verification]`:** Any review SLA, scope requirement, pricing gate, or console behavior not directly confirmed in retrieved official docs or live console testing must go into `uncertainties` prefixed with `[Needs Live Verification]`. Never fabricate SLAs or set `tested_live: true` without real console testing.
4. **Include Exact Official Doc URLs:** Every guide must cite valid official provider documentation URLs in `sources` and reference Composio's standard callback URI `https://backend.composio.dev/api/v1/auth-apps/add`.
5. **Never Store Client Secrets:** Never include real API keys, OAuth `client_secret` values, refresh tokens, or `.env` contents in prompts, JSON data, code, or logs.
