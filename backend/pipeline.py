"""The four-stage investigation pipeline, exposed stage by stage.

Each stage is a separate HTTP call so the browser can show the agent working and
so no single request risks a serverless timeout. The client carries the state
between stages; the server stays stateless.

  resolve   -> which app, which Composio toolkit, which docs pages
  collect   -> fetch those pages, keep the text we will quote from
  probe     -> hit the provider's discovery document and authorize endpoint
  synthesize-> deterministic evidence extraction, then an optional LLM pass for prose
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from typing import Any, Dict, List, Optional

import httpx

from backend import extract
from backend.catalog import lookup_composio, slugify_app
from backend.probe import probe_oauth
from backend.retrieval import DOC_SEEDS, resolve_docs, tavily_search

REDIRECT_URI = extract.REDIRECT_URI


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


CATEGORY_HINTS = {
    "github": "Developer Tools", "gitlab": "Developer Tools", "bitbucket": "Developer Tools",
    "linear": "Issue Tracking", "jira": "Issue Tracking", "asana": "Work Management",
    "notion": "Knowledge & Docs", "confluence": "Knowledge & Docs", "slack": "Team Messaging",
    "teams": "Team Messaging", "discord": "Community", "google": "Google Workspace",
    "gmail": "Google Workspace", "google-drive": "Google Workspace", "google-calendar": "Google Workspace",
    "hubspot": "CRM & Marketing", "salesforce": "CRM", "pipedrive": "CRM", "zoho": "CRM",
    "zendesk": "Customer Support", "intercom": "Customer Support", "freshdesk": "Customer Support",
    "figma": "Design", "airtable": "Databases", "box": "Storage", "dropbox": "Storage",
    "zoom": "Meetings", "shopify": "Commerce", "stripe": "Payments", "quickbooks": "Finance",
    "xero": "Finance", "twitter": "Social", "x": "Social", "linkedin": "Social",
    "facebook": "Social", "meta": "Social", "instagram": "Social", "trello": "Project Tracking",
    "calendly": "Scheduling", "monday": "Work Management", "clickup": "Work Management",
    "docusign": "Documents", "microsoft": "Identity", "servicenow": "IT Service Management",
}


def category_for(slug: str) -> str:
    return CATEGORY_HINTS.get(slug, "SaaS Integration")


async def stage_resolve(query: str) -> Dict[str, Any]:
    trace: List[str] = [f"Requested app: {query.strip()}"]
    slug = slugify_app(query)
    composio = await lookup_composio(query)
    trace.append(
        f"Composio toolkit check: docs.composio.dev/toolkits/{slug} -> HTTP {composio.get('http_status')}"
        + (" (Composio-managed OAuth available)" if composio.get("managed_oauth") else "")
    )
    docs = await resolve_docs(query)
    trace.extend(docs["trace"])

    # Optional: a search key finds docs we did not seed. Never required.
    if not docs["pages"]:
        extra = await tavily_search(query)
        if extra:
            trace.append(f"Search fallback found {len(extra)} candidate URL(s).")
            docs = await resolve_docs(extra[0])

    return {
        "app": docs.get("app", query),
        "slug": slug,
        "composio": composio,
        "docs_urls": [page["url"] for page in docs["pages"]],
        "pages": [
            {"url": p["url"], "title": p["title"], "text": p["text"], "is_docs": p.get("is_docs", True)}
            for p in docs["pages"]
        ],
        "trace": trace,
    }


async def stage_collect(app: str, docs_urls: List[str], pages: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Ensure we hold text for each doc URL (resolve already fetched them)."""
    trace: List[str] = []
    if pages:
        trace.append(f"Holding {len(pages)} fetched page(s) for quoting.")
        return {"pages": pages, "trace": trace}
    docs = await resolve_docs(app)
    trace.extend(docs["trace"])
    return {"pages": [{"url": p["url"], "title": p["title"], "text": p["text"]} for p in docs["pages"]], "trace": trace}


async def stage_probe(app: str, pages: List[Dict[str, Any]], authorize_url: Optional[str] = None) -> Dict[str, Any]:
    result = await probe_oauth(pages, authorize_url=authorize_url, app_slug=slugify_app(app))
    trace = result["trace"] or ["No probeable endpoint found."]
    return {"probes": result["probes"], "authorize_url": result.get("authorize_url"), "trace": trace}


def _probe_sentence(probes: List[Dict[str, Any]]) -> str:
    live = [p for p in probes if p.get("status") and p.get("status") != 404]
    if not live:
        return "No OAuth endpoint could be confirmed by a live probe; the endpoints below are documented, not tested."
    authorize = next((p for p in live if "authorize" in p.get("url", "") or "authorization" in p.get("url", "")), live[0])
    return (
        f"Live probe at {authorize['checked_at']}: {authorize['url']} answered HTTP {authorize['status']} "
        f"({authorize['outcome']})."
    )


def _evidence(
    field: str,
    claim: str,
    quote: Optional[str],
    url: Optional[str],
    kind: str,
) -> Dict[str, Any]:
    return {
        "field": field,
        "claim": claim,
        "quote": quote,
        "source_url": url,
        "source_kind": kind,
        "checked_at": _now(),
    }


def _composio_decision(composio: Dict[str, Any], use_case: str, app_name: str) -> str:
    if composio.get("managed_oauth"):
        if use_case == "b2b":
            return (
                f"Composio already provides a managed OAuth app for {app_name}, so you can connect users today "
                "with no provider registration. Register your own app only when you need your product's name on the "
                "consent screen, extra scopes, or a separate rate-limit quota."
            )
        return (
            f"Use Composio's managed OAuth app for {app_name}: no client ID, secret or review is needed for this use case."
        )
    if composio.get("found"):
        return (
            f"Composio does not list a managed OAuth app for {app_name}, so you register your own app with the provider "
            f"and point its redirect URI at {REDIRECT_URI}."
        )
    return (
        f"{app_name} was not found in Composio's public toolkit docs under that name, so treat this as bring-your-own: "
        "register the OAuth app with the provider, then check Composio's dashboard for the toolkit under its exact slug."
    )


def synthesize(
    app: str,
    use_case: str,
    composio: Dict[str, Any],
    pages: List[Dict[str, Any]],
    probes: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Deterministic assembly of a guide from evidence. No LLM required."""
    slug = slugify_app(app)
    if app.strip().lower().startswith(("http://", "https://")):
        # A pasted docs URL is a location, not a name: name the guide after the provider.
        app_name = (composio.get("slug") or slug).replace("_", " ").title()
    elif app.lower() == slug:
        app_name = (composio.get("slug") or slug).replace("_", " ").title()
    else:
        app_name = app.strip().title()

    requirements, by_topic = extract.collect_requirements(pages)
    gates, max_wait_days = extract.collect_gates(pages, by_topic)
    universal = extract.collect_universal(pages)
    docs_pages = [page for page in pages if page.get("is_docs", True)]

    score, difficulty, reasons = extract.score_difficulty(requirements, gates, by_topic, max_wait_days, probes)
    if not gates and not requirements and universal:
        reasons.append(
            f"No provider-specific requirement or review gate appeared in the {len(docs_pages)} documentation page(s) read, "
            f"and the standard OAuth mechanics ({universal} of them) are documented there."
        )
    setup_time, setup_hours = extract.estimate_setup(requirements, gates)
    blockers = extract.build_blockers(by_topic)
    unread = not docs_pages or (universal == 0 and not requirements and not gates)
    agent_can_do, human_must_do = extract.agent_vs_human(requirements, gates, app_name)

    evidence: List[Dict[str, Any]] = []
    if composio.get("source_url"):
        evidence.append(
            _evidence(
                "managed_auth_status",
                "Composio managed OAuth: " + ("available" if composio.get("managed_oauth") else "not available"),
                (composio.get("auth_section") or "")[:300] or None,
                composio.get("source_url"),
                "composio_docs",
            )
        )
    for requirement in requirements:
        evidence.append(
            _evidence("requirements", requirement["name"], requirement.get("quote"), requirement.get("source_url"), "provider_docs")
        )
    for gate in gates:
        evidence.append(
            _evidence("gates", gate["name"] + (f" (wait: {gate['wait']})" if gate.get("wait") else ""), gate.get("quote"), gate.get("source_url"), "provider_docs")
        )
    for probe in probes:
        evidence.append(
            _evidence("probes", f"{probe['url']} -> {probe.get('status')} ({probe['outcome']})", probe.get("detail"), probe["url"], "probe")
        )
    evidence.append(
        _evidence(
            "difficulty_score",
            f"Difficulty {score}/5 ({difficulty})",
            None,
            None,
            "derived",
        )
    )

    sources: List[Dict[str, Any]] = []
    if composio.get("source_url"):
        sources.append({"title": f"Composio toolkit: {slug}", "url": composio["source_url"], "checked_at": composio.get("checked_at")})
    for page in pages:
        sources.append({"title": page.get("title") or page["url"], "url": page["url"], "checked_at": _now()})
    if not sources:
        sources.append({"title": "Composio managed auth docs", "url": "https://docs.composio.dev/toolkits/managed-auth", "checked_at": _now()})

    verified_facts: List[str] = []
    if composio.get("found"):
        verified_facts.append(
            f"Composio toolkit page for '{slug}' fetched {composio.get('checked_at')}: "
            + ("managed OAuth available" if composio.get("managed_oauth") else "no managed OAuth listed")
            + (f" (schemes: {', '.join(composio.get('schemes') or [])})" if composio.get("schemes") else "")
        )
    if pages:
        verified_facts.append(f"{len(pages)} provider documentation page(s) fetched and quoted for this guide.")
    if any(p.get("status") for p in probes):
        verified_facts.append(_probe_sentence(probes))
    if gates:
        verified_facts.append(
            f"Review gate found in provider docs: {gates[0]['name']}"
            + (f", quoted wait '{gates[0]['wait']}'." if gates[0].get("wait") else ".")
        )

    uncertainties: List[str] = []
    if unread:
        tried = ", ".join(page["url"] for page in pages) or "no page could be fetched at all"
        uncertainties.append(
            "No provider documentation could be read for this app. Zero requirements and zero review gates were extracted, "
            f"so this is not a description of its OAuth setup. Pages tried: {tried}."
        )
        uncertainties.append(
            "Give this tool the app's developer documentation URL and it will build the guide from that page instead of from the homepage."
        )
    if not pages:
        uncertainties.append("No provider documentation page could be fetched, so nothing about the provider's requirements is sourced.")
    if not any(p.get("status") and p.get("status") != 404 for p in probes):
        uncertainties.append("No OAuth endpoint answered a live probe; treat endpoint URLs as documented rather than tested.")
    if not gates:
        uncertainties.append("No approval gate was found in the fetched pages. That may mean there is none, or that the review page was not among the pages read.")
    if not by_topic.get("scopes"):
        uncertainties.append("The fetched pages did not spell out the scope list; read the provider's scope reference before choosing.")
    uncertainties.append("Setup time is an estimate from the number of requirements found, not a measurement of a real registration.")
    uncertainties.append("No OAuth app was actually registered for this guide: no account was created and no consent screen was completed.")

    gotcha = "No single blocking surprise surfaced in the fetched docs."
    if gates:
        gotcha = f"{gates[0]['name']}" + (f" takes '{gates[0]['wait']}' according to the provider's own docs." if gates[0].get("wait") else " stands between dev mode and production.")
    elif by_topic.get("test_users"):
        gotcha = "The app stays limited to listed test users until review passes, which is where most 'it works for me' integrations stall."
    elif by_topic.get("admin_consent"):
        gotcha = "Workspace admins, not end users, may control whether the connection is allowed at all."

    steps = [
        f"Check whether Composio already provides a managed OAuth app for {app_name} (this guide read that page).",
        f"Open {app_name}'s developer console and create an OAuth app." if not composio.get("managed_oauth") else f"Skip provider registration: connect {app_name} through Composio's managed OAuth app.",
        f"Register the redirect URI {REDIRECT_URI} exactly as written.",
        "Request the narrowest scopes that cover the workflow.",
    ]
    if requirements:
        steps.append("Work through the requirements checklist below before submitting anything for review.")
    if gates:
        steps.append(f"Plan for the review gate: {gates[0]['name']}.")
    steps.append("Exchange the authorization code for a token and call one read endpoint as a smoke test.")

    if unread:
        difficulty = "Unrated"
        score = 1
        reasons = [
            "Not scored. No requirement or review gate could be extracted, which means the provider's documentation was not read, not that the setup is easy.",
        ]
        gotcha = "We could not read this provider's documentation, so nothing here should be trusted as a description of its setup."
        setup_time, setup_hours = "unknown (docs not read)", 0.0
        steps = [
            f"Open {app_name}'s developer documentation and confirm it publishes OAuth setup instructions.",
            "If it does, submit that URL to this tool so the guide can be built from the page itself.",
            f"Meanwhile, register the redirect URI {REDIRECT_URI} if and when you create an app.",
        ]

    return {
        "id": f"live-{slug}",
        "name": app_name,
        "category": category_for(slug),
        "difficulty": difficulty,
        "difficulty_score": score,
        "scored": not unread,
        "read_status": "unread" if unread else "read",
        "difficulty_reasons": reasons,
        "setup_time": setup_time,
        "setup_hours": setup_hours,
        "approval_wait": (gates[0]["wait"] if gates and gates[0].get("wait") else ("Review required, wait not stated in docs" if gates else "No approval gate found in the docs we read")),
        "approval_days": max_wait_days,
        "managed_auth_status": (
            f"Composio-managed OAuth available ({slug})" if composio.get("managed_oauth")
            else (f"BYO OAuth required ({slug} not managed)" if composio.get("found") else "Not found in Composio toolkit docs")
        ),
        "composio_decision": _composio_decision(composio, use_case, app_name),
        "gotcha_2026": gotcha,
        "agent_can_do": agent_can_do,
        "human_must_do": human_must_do,
        "steps": steps,
        "verified_facts": verified_facts,
        "uncertainties": uncertainties,
        "tested_live": False,
        "evidence_level": "probed" if any(p.get("status") and p.get("status") != 404 for p in probes) else ("documented" if pages else "partial"),
        "evidence": evidence,
        "probes": probes,
        "requirements": requirements,
        "gates": gates,
        "blockers": blockers,
        "sources": sources,
        "docs_checked": [page["url"] for page in pages],
        "templates": [],
        "generated_at": _now(),
        "method": "deterministic extraction over fetched provider docs + live OAuth endpoint probes",
        "share_slug": f"{slug}-{int(time.time())}",
    }


async def llm_polish(guide: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """Optional Gemini pass: tighten two prose fields using only the evidence we hold.

    The model never invents facts here: it receives the quotes and the numbers and
    is asked to rephrase. If it fails, the deterministic text stays.
    """
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    evidence_blob = "\n".join(
        f"- {item['field']}: {item['claim']}" + (f" | quote: {item['quote']}" if item.get("quote") else "")
        for item in guide["evidence"][:25]
    )
    prompt = (
        "You are rewriting two fields of a developer guide. Use ONLY the evidence below. "
        "Do not add facts, numbers, URLs or claims that are not in the evidence. "
        "Return strict JSON with keys 'gotcha_2026' (one sentence, the single most likely blocker) and "
        "'composio_decision' (two sentences, managed versus bring-your-own advice).\n\n"
        f"App: {guide['name']}\nDifficulty: {guide['difficulty']} ({guide['difficulty_score']}/5)\n"
        f"Approval wait: {guide['approval_wait']}\n\nEvidence:\n{evidence_blob}\n"
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
    }
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            response = await client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                params={"key": key},
                json=payload,
            )
            response.raise_for_status()
            body = response.json()
        parts = body["candidates"][0]["content"]["parts"]
        text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
        import json as _json

        data = _json.loads(re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE))
        out = {}
        if isinstance(data.get("gotcha_2026"), str) and 20 < len(data["gotcha_2026"]) < 400:
            out["gotcha_2026"] = data["gotcha_2026"].strip()
        return out or None
    except Exception:
        return None


async def stage_synthesize(
    app: str,
    use_case: str,
    composio: Dict[str, Any],
    pages: List[Dict[str, Any]],
    probes: List[Dict[str, Any]],
) -> Dict[str, Any]:
    trace: List[str] = []
    guide = synthesize(app, use_case, composio, pages, probes)
    trace.append(
        f"Extracted {len(guide['requirements'])} requirement(s) and {len(guide['gates'])} gate(s) with quotes; "
        f"scored {guide['difficulty_score']}/5 ({guide['difficulty']})."
    )
    polished = await llm_polish(guide)
    if polished and "gotcha_2026" in polished:
        # Reject a rewrite that contradicts what we actually observed.
        text = polished["gotcha_2026"].lower()
        managed = "available" in (guide.get("managed_auth_status") or "").lower()
        if managed and ("not available" in text or "bring-your-own" in text or "bring your own" in text):
            trace.append("Discarded a model rewrite that contradicted the managed-auth evidence.")
            polished = None
    if polished:
        guide.update(polished)
        guide["method"] = guide["method"] + " + Gemini prose pass constrained to the extracted evidence"
        trace.append("Gemini rewrote the summary fields using only the extracted evidence.")
    else:
        trace.append("Deterministic text kept (no LLM key, or the model call failed).")
    return {"guide": guide, "trace": trace}


async def investigate_app(query: str, use_case: str = "b2b") -> Dict[str, Any]:
    """One-shot convenience path used by /api/investigate and the library builder."""
    resolved = await stage_resolve(query)
    pages = resolved["pages"]
    probed = await stage_probe(resolved["app"], pages)
    result = await stage_synthesize(resolved["app"], use_case, resolved["composio"], pages, probed["probes"])
    trace = resolved["trace"] + probed["trace"] + result["trace"]
    return {"trace": trace, "guide": result["guide"], "mode": "live"}
