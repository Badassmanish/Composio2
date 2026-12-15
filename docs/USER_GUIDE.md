# Using Composio OAuth Compass

A short guide for someone opening this for the first time. Written to be read on a phone.

**Live app:** https://composio2.vercel.app
**Source:** https://github.com/Badassmanish/Composio2

---

## What problem this solves

You are building an agent, and your users need to connect an app like Slack or Google. Before you launch, you may have to register an OAuth app with that provider and get it approved. The provider's docs will tell you how to make the API call. They will not tell you whether this takes twenty minutes or six weeks, what will get you rejected, or whether Composio already has an app you can just use.

This tool answers those four questions per app, and shows its evidence.

## The three screens

### 1. Library

The list on the left is 29 apps, each with a difficulty label, an estimated hands-on setup time, and the longest approval wait found in that provider's own documentation.

Tap any app to open its guide on the right. You get:

- **Setup effort** and **approval wait** as two separate numbers, because they cost different things: your time versus your launch date.
- **Composio decision.** Whether Composio already provides a managed OAuth app for this provider, which means you register nothing. This is read live from Composio's toolkit page each time, not stored.
- **Requirements**, each with the sentence from the provider's docs that states it and a link to that page.
- **Review gates.** What sits between "works on my machine" and "in production", with the quoted wait.
- **Live probes.** We call the provider's authorize endpoint with a fake client ID and record what it says. That is how you know the endpoint exists rather than being told it does.
- **When it breaks.** The failures that actually happen, with the cause and the fix.
- **What was read.** Every page the guide was built from, with the time it was fetched.

The button at the bottom copies a link that opens this exact guide.

### 2. Live Agent Investigator

Type any app name or docs URL. The agent runs four stages in front of you:

1. **resolve.** Checks Composio's toolkit page for that app, then finds the provider's developer docs.
2. **collect.** Fetches those pages and keeps the text it will quote.
3. **probe.** Calls the OAuth discovery document and the authorize endpoint.
4. **synthesize.** Extracts requirements and gates with quotes, scores difficulty, and writes the guide.

The black panel is the trace. It is not decoration: it is the agent telling you which URLs it read, which endpoint it hit, and what came back. If it found nothing, the trace says so.

### 3. Verification & Decisions

Why the tool is built this way, and the record of what was verified and what was not.

## How to read the difficulty score

It is 1 to 5, and every point is listed under "Why this difficulty".

- Start at 1.
- Add one for six or more stated requirements.
- Add one for a review or verification gate.
- Add one for a business-verification or security-audit requirement.
- Add one for a documented wait of 14 days or more.

1 to 2 is **Easy**, 3 is **Medium**, 4 to 5 is **Hard**.

A guide that names a review gate can never be Easy: those two statements would contradict each other.

**Unrated** is a real answer. It means we could not read the provider's documentation. The guide then refuses a score, lists the pages it tried, keeps whatever the probes saw, and asks you for the docs URL. An app we could not read is not an easy app.

## What the tool does not claim

- **No OAuth app was registered to build these guides.** No consent screen was completed and no review was submitted. Every guide says "console test pending" for that reason.
- **Setup time is an estimate**, from the number of requirements found. It is labelled as an estimate everywhere it appears.
- **Approval waits are quoted, not experienced.** Where the provider states no number, the guide says "wait not stated in docs" instead of borrowing one.
- **Requirements are provider-specific only.** Registering a redirect URI and handling refresh tokens are true of every OAuth provider, so they are treated as standard steps, not as evidence about this one.
- **Some providers cannot be read.** If their docs are rendered client-side, sit behind a login, or never state a requirement, the guide says so. Seven providers were dropped from the library rather than written from memory: QuickBooks and Xero because their documentation is client-side only, and Calendly, Datadog, Freshdesk, Servicenow and X because the stricter evidence rules left them with nothing to stand on.

## If something looks wrong

Every claim in a guide has a link next to it. Click the link. If the quoted sentence is not on that page, the guide is wrong and should not be trusted, and that is worth reporting.

## Running it yourself

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --reload
```

No API keys are required. `GEMINI_API_KEY` only rephrases two summary fields using the evidence already extracted, and `TAVILY_API_KEY` only speeds up finding a provider's docs.
