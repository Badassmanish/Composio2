"""4-stage live OAuth research agent with strict Pydantic v2 validation and fallback."""

from __future__ import annotations

import html
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus, urlparse

import httpx

from backend.schemas import BlockerTemplate, OAuthGuide, SourceLink

BASE_DIR = Path(__file__).resolve().parent.parent
PROMPTS_DIR = BASE_DIR / "prompts"
CATALOG_PATH = BASE_DIR / "backend" / "data" / "composio_catalog.json"
REDIRECT_URI = "https://backend.composio.dev/api/v1/auth-apps/add"
HTTP_TIMEOUT_SECONDS = 15.0

# Well-known heuristic defaults for common unfamiliar apps when offline/fallback mode is active
HEURISTIC_HINTS: Dict[str, Dict[str, Any]] = {
    "zendesk": {
        "name": "Zendesk",
        "category": "Customer Support",
        "difficulty": "Medium",
        "setup_time": "~30 mins",
        "setup_hours": 0.5,
        "approval_wait": "Instant (Private Subdomain) / Marketplace Review [Needs Live Verification]",
        "approval_days": 14,
        "gotcha_2026": "Zendesk OAuth apps are subdomain-scoped unless approved as a Global OAuth client for multi-tenant B2B SaaS [Needs Live Verification].",
        "docs_url": "https://developer.zendesk.com/api-reference/ticketing/oauth/oauth_clients/",
    },
    "figma": {
        "name": "Figma",
        "category": "Design & Prototyping",
        "difficulty": "Easy",
        "setup_time": "~20 mins",
        "setup_hours": 0.33,
        "approval_wait": "Instant (Private/Dev) / Public Review [Needs Live Verification]",
        "approval_days": 7,
        "gotcha_2026": "Figma OAuth requires explicit files:read / file_comments:write scopes and enforces strict redirect URI exact matching [Needs Live Verification].",
        "docs_url": "https://www.figma.com/developers/api#oauth2",
    },
    "salesforce": {
        "name": "Salesforce",
        "category": "CRM & Enterprise",
        "difficulty": "Hard",
        "setup_time": "~90 mins",
        "setup_hours": 1.5,
        "approval_wait": "2-8+ weeks (AppExchange Security Review) [Needs Live Verification]",
        "approval_days": 45,
        "gotcha_2026": "Salesforce Connected Apps / External Client Apps have propagation delays (up to 10 mins) and require AppExchange Security Review for public B2B distribution [Needs Live Verification].",
        "docs_url": "https://help.salesforce.com/s/articleView?id=sf.connected_app_overview.htm&type=5",
    },
    "jira": {
        "name": "Jira",
        "category": "Issue Tracking",
        "difficulty": "Medium",
        "setup_time": "~30 mins",
        "setup_hours": 0.5,
        "approval_wait": "Instant (3LO OAuth App) / Marketplace Review [Needs Live Verification]",
        "approval_days": 14,
        "gotcha_2026": "Atlassian OAuth 2.0 (3LO) requires granular classic/granular Jira scopes and cloudId resolution via accessible-resources before API calls [Needs Live Verification].",
        "docs_url": "https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/",
    },
    "discord": {
        "name": "Discord",
        "category": "Community & Chat",
        "difficulty": "Easy",
        "setup_time": "~15 mins",
        "setup_hours": 0.25,
        "approval_wait": "Instant (<100 guilds) / Privileged Intents Verification [Needs Live Verification]",
        "approval_days": 7,
        "gotcha_2026": "Discord bot/OAuth apps scaling past 75-100 servers require Discord verification and privileged gateway intent approval (Message Content / Guild Members) [Needs Live Verification].",
        "docs_url": "https://discord.com/developers/docs/topics/oauth2",
    },
}


def _slugify(value: str) -> str:
    parsed = urlparse(value)
    raw = parsed.netloc or value
    slug = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")
    slug = slug[:48].strip("-") or "app"
    return slug if slug.startswith("live-") else f"live-{slug}"


def _extract_app_name(query: str) -> str:
    if query.startswith(("http://", "https://")):
        parsed = urlparse(query)
        host = parsed.netloc.lower().replace("www.", "").replace("developer.", "").replace("developers.", "").replace("docs.", "")
        root = host.split(".")[0] if host else "Custom App"
        return root.title()
    return query.strip()


def _strip_html(raw_html: str) -> Tuple[str, str]:
    """Return (title, cleaned_text) from HTML."""
    title_match = re.search(r"<title[^>]*>(.*?)</title>", raw_html, flags=re.IGNORECASE | re.DOTALL)
    title = html.unescape(re.sub(r"\s+", " ", title_match.group(1))).strip() if title_match else "Official Developer Documentation"
    cleaned = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(re.sub(r"\s+", " ", cleaned)).strip()
    return title[:120], cleaned[:3500]


def _load_catalog() -> Dict[str, Any]:
    if not CATALOG_PATH.exists():
        return {"toolkits": {}}
    try:
        return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"toolkits": {}}


def lookup_composio_catalog(query: str) -> Dict[str, Any]:
    """Stage 1: Check composio_catalog.json for Managed vs. BYO status."""
    catalog = _load_catalog()
    toolkits: Dict[str, Any] = catalog.get("toolkits", {})
    app_name = _extract_app_name(query).lower()
    normalized = re.sub(r"[^a-z0-9]+", "", app_name)

    for slug, entry in toolkits.items():
        entry_name = str(entry.get("name", "")).lower()
        if slug == app_name or entry_name == app_name or re.sub(r"[^a-z0-9]+", "", slug) == normalized:
            return {
                "found": True,
                "slug": slug,
                "name": entry.get("name", slug.title()),
                "managed_oauth": bool(entry.get("managed_oauth")),
                "schemes": list(entry.get("schemes") or []),
            }
    return {
        "found": False,
        "slug": re.sub(r"[^a-z0-9]+", "-", app_name).strip("-") or "custom",
        "name": _extract_app_name(query),
        "managed_oauth": False,
        "schemes": [],
    }


async def retrieve_official_docs(query: str) -> Tuple[List[Dict[str, str]], str]:
    """Stage 2: Direct URL fetch or Tavily web search with strict 15s timeout."""
    snippets: List[Dict[str, str]] = []
    if query.startswith(("http://", "https://")):
        try:
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS, follow_redirects=True) as client:
                resp = await client.get(query, headers={"User-Agent": "ComposioOAuthCompass/1.0"})
                resp.raise_for_status()
                title, text = _strip_html(resp.text)
                snippets.append({"title": title, "url": str(resp.url), "content": text})
                return snippets, "direct_url"
        except Exception as exc:
            return [{"title": "Provided URL (Fetch Failed)", "url": query, "content": f"Direct fetch failed ({type(exc).__name__})."}], "url_failed"

    tavily_key = os.environ.get("TAVILY_API_KEY", "").strip()
    if not tavily_key:
        return [], "no_tavily_key"

    search_query = f'"{query}" OAuth 2.0 developer app registration review scopes'
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
            resp = await client.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": tavily_key,
                    "query": search_query,
                    "search_depth": "basic",
                    "max_results": 3,
                },
            )
            resp.raise_for_status()
            data = resp.json()
        for item in data.get("results", [])[:3]:
            url = item.get("url")
            if url:
                snippets.append(
                    {
                        "title": str(item.get("title") or f"{query} Developer Docs"),
                        "url": str(url),
                        "content": str(item.get("content") or "")[:1500],
                    }
                )
        return snippets, "tavily_live"
    except Exception:
        return [], "tavily_failed"


def _compose_prompt(app_name: str, use_case: str, catalog_info: Dict[str, Any], snippets: List[Dict[str, str]]) -> str:
    persona = (PROMPTS_DIR / "system_persona.md").read_text(encoding="utf-8")
    guardrails = (PROMPTS_DIR / "oauth_guardrails.md").read_text(encoding="utf-8")
    template = (PROMPTS_DIR / "investigator_prompt.md").read_text(encoding="utf-8")

    if catalog_info["found"] and catalog_info["managed_oauth"]:
        catalog_text = (
            f"FOUND in composio_catalog.json (slug='{catalog_info['slug']}'). "
            f"Composio Managed OAuth2 IS available (schemes: {catalog_info['schemes']})."
        )
    elif catalog_info["found"]:
        catalog_text = (
            f"FOUND in composio_catalog.json (slug='{catalog_info['slug']}'), "
            f"but managed OAuth2 is NOT enabled (schemes: {catalog_info['schemes']}). BYO registration required."
        )
    else:
        catalog_text = (
            f"NOT FOUND in local composio_catalog.json baseline for '{app_name}'. "
            "Assume BYO OAuth registration unless confirmed in Composio dashboard [Needs Live Verification]."
        )

    if snippets:
        snippet_text = "\n\n".join(
            f"[{idx}] {s['title']} ({s['url']})\n{s['content']}"
            for idx, s in enumerate(snippets, start=1)
        )
    else:
        snippet_text = "No live documentation snippets retrieved. Mark all unverified details with [Needs Live Verification]."

    filled = (
        template.replace("{{APP_NAME}}", app_name)
        .replace("{{USE_CASE}}", use_case)
        .replace("{{CATALOG_STATUS}}", catalog_text)
        .replace("{{DOC_SNIPPETS}}", snippet_text)
    )
    return f"{persona}\n\n{guardrails}\n\n{filled}"


def _extract_json_block(text: str) -> Dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


async def _call_gemini(prompt: str) -> Optional[Dict[str, Any]]:
    import asyncio

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
        for attempt in range(2):
            resp = await client.post(url, params={"key": api_key}, json=payload)
            if resp.status_code in (429, 503) and attempt == 0:
                await asyncio.sleep(1.0)
                continue
            resp.raise_for_status()
            body = resp.json()
            parts = body["candidates"][0]["content"]["parts"]
            text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
            return _extract_json_block(text)
    return None


async def _call_openai(prompt: str) -> Optional[Dict[str, Any]]:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        return None
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    url = "https://api.openai.com/v1/chat/completions"
    payload = {
        "model": model,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": "Output strictly valid JSON matching the OAuthGuide schema."},
            {"role": "user", "content": prompt},
        ],
    }
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS) as client:
        resp = await client.post(
            url,
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
        )
        resp.raise_for_status()
        body = resp.json()
    text = body["choices"][0]["message"]["content"]
    return _extract_json_block(text)


def _normalize_guide_payload(
    raw: Dict[str, Any],
    query: str,
    catalog_info: Dict[str, Any],
    snippets: List[Dict[str, str]],
) -> OAuthGuide:
    """Repair minor LLM output variance and enforce strict OAuthGuide validation."""
    raw["id"] = _slugify(str(raw.get("id") or query))
    raw["tested_live"] = False

    uncertainties = [
        item if "[Needs Live Verification]" in item else f"[Needs Live Verification] {item}"
        for item in (raw.get("uncertainties") or [])
    ]
    if not uncertainties:
        uncertainties = ["[Needs Live Verification] Live OAuth console flow and exact review SLA not yet tested."]
    raw["uncertainties"] = uncertainties

    if not raw.get("sources"):
        if snippets:
            raw["sources"] = [{"title": s["title"], "url": s["url"]} for s in snippets]
        else:
            raw["sources"] = [
                {
                    "title": f"{catalog_info['name']} OAuth Documentation Search",
                    "url": f"https://www.google.com/search?q={quote_plus(catalog_info['name'] + ' OAuth 2.0 developer docs')}",
                }
            ]

    return OAuthGuide.model_validate(raw)


def _build_heuristic_fallback(
    query: str,
    use_case: str,
    catalog_info: Dict[str, Any],
    snippets: List[Dict[str, str]],
) -> OAuthGuide:
    """Stage 4 graceful fallback when API keys are absent or external calls fail."""
    app_name = catalog_info["name"]
    hint = HEURISTIC_HINTS.get(app_name.lower(), {})
    display_name = hint.get("name", app_name)

    if catalog_info["found"] and catalog_info["managed_oauth"]:
        managed_status = f"Composio Managed OAuth2 Available ({catalog_info['slug']})"
        if use_case == "b2b":
            decision = (
                f"Composio Managed Auth is available for {display_name} to test immediately. "
                "For customer-facing B2B SaaS, evaluate BYO OAuth so end users see your product brand on the consent screen."
            )
        elif use_case == "triggers":
            decision = (
                f"Start with Composio Managed Auth ({catalog_info['slug']}), and verify whether all required webhook/event triggers are enabled "
                "or if BYO OAuth is needed [Needs Live Verification]."
            )
        else:
            decision = f"Use Composio Managed Auth ({catalog_info['slug']}) for internal workflows to skip custom OAuth app registration."
    elif catalog_info["found"]:
        managed_status = f"BYO OAuth Required ({catalog_info['slug']} — Managed OAuth2 not enabled)"
        decision = f"Register a Bring-Your-Own (BYO) OAuth 2.0 app in {display_name}'s developer portal and attach credentials to Composio."
    else:
        managed_status = "Not in local Composio baseline catalog (Verify in Composio Dashboard)"
        decision = (
            f"Check Composio's live toolkit catalog for '{display_name}' first; if absent or requiring custom B2B branding ({use_case}), "
            "register a BYO OAuth 2.0 app and point its redirect URI to Composio."
        )

    sources: List[SourceLink] = []
    for s in snippets:
        try:
            sources.append(SourceLink(title=s["title"], url=s["url"]))
        except Exception:
            continue
    if not sources:
        fallback_url = query if query.startswith(("http://", "https://")) else hint.get(
            "docs_url",
            f"https://www.google.com/search?q={quote_plus(display_name + ' OAuth 2.0 developer documentation')}",
        )
        sources = [
            SourceLink(title=f"{display_name} OAuth Reference", url=fallback_url),
            SourceLink(title="Composio Managed Auth Docs", url="https://docs.composio.dev/toolkits/managed-auth"),
        ]

    verified_facts = [
        f"Composio catalog status checked: {managed_status}.",
        f"Standard Composio callback URI is {REDIRECT_URI}.",
    ]
    if snippets:
        verified_facts.append(f"Retrieved {len(snippets)} live documentation snippet(s) for {display_name}.")

    uncertainties = [
        f"[Needs Live Verification] Heuristic blueprint generated in fallback mode for use case '{use_case}' (live LLM synthesis inactive).",
        f"[Needs Live Verification] Confirm exact OAuth 2.0 scopes, token expiry/refresh behavior, and marketplace review SLA in {display_name}'s developer console.",
    ]

    templates: List[BlockerTemplate] = []
    if snippets:
        templates.append(
            BlockerTemplate(
                title=f"{display_name} OAuth Registration Summary",
                format="markdown",
                content=(
                    f"- **App:** {display_name}\n"
                    f"- **Use Case:** `{use_case}`\n"
                    f"- **Redirect URI:** `{REDIRECT_URI}`\n"
                    f"- **Composio Catalog:** {managed_status}"
                ),
            )
        )

    return OAuthGuide(
        id=_slugify(query),
        name=display_name,
        category=hint.get("category", "SaaS Integration"),
        difficulty=hint.get("difficulty", "Medium"),
        setup_time=hint.get("setup_time", "~30 mins [Needs Live Verification]"),
        setup_hours=float(hint.get("setup_hours", 0.5)),
        approval_wait=hint.get("approval_wait", "Instant (Dev) / Marketplace Review [Needs Live Verification]"),
        approval_days=int(hint.get("approval_days", 14)),
        managed_auth_status=managed_status,
        composio_decision=decision,
        gotcha_2026=hint.get(
            "gotcha_2026",
            f"Confirm whether {display_name} restricts multi-tenant installs to approved marketplace apps or enforces workspace admin consent [Needs Live Verification].",
        ),
        agent_can_do=[
            f"Inspect {display_name} developer documentation for OAuth 2.0 authorize/token endpoints and minimal scopes",
            f"Pre-configure Composio Auth Config with redirect URI {REDIRECT_URI}",
            "Generate environment variable bindings without committing secrets",
        ],
        human_must_do=[
            f"Log into {display_name} developer console with admin/2FA credentials",
            "Create OAuth client and securely paste Client ID + Client Secret into Composio",
            "Complete any vendor-specific app review questionnaire or security verification",
        ],
        steps=[
            f"Check Composio dashboard to confirm live managed auth availability for {display_name}.",
            f"Open {display_name} Developer Portal and create an OAuth 2.0 application.",
            f"Set the OAuth Redirect / Callback URI to {REDIRECT_URI}.",
            "Select the minimum required OAuth scopes for your agent workflow.",
            "Save Client ID and Client Secret in Composio Auth Config and test an end-to-end connection.",
        ],
        verified_facts=verified_facts,
        uncertainties=uncertainties,
        tested_live=False,
        sources=sources,
        templates=templates,
    )


async def investigate_app(query: str, use_case: str = "b2b") -> Dict[str, Any]:
    """Run the 4-stage live OAuth investigation pipeline and return trace + validated OAuthGuide."""
    trace: List[str] = []
    app_name = _extract_app_name(query)

    # Step 1: Composio Catalog Lookup
    catalog_info = lookup_composio_catalog(query)
    if catalog_info["found"]:
        managed_label = "Managed OAuth2 Available" if catalog_info["managed_oauth"] else "BYO OAuth Required"
        trace.append(f"[Stage 1/4] Catalog Lookup: Matched '{catalog_info['slug']}' -> {managed_label}.")
    else:
        trace.append(f"[Stage 1/4] Catalog Lookup: '{app_name}' not in local baseline catalog -> assuming BYO check needed.")

    # Step 2: Live Documentation Retrieval
    snippets, retrieval_mode = await retrieve_official_docs(query)
    if retrieval_mode == "direct_url":
        trace.append(f"[Stage 2/4] Docs Retrieval: Fetched & sanitized URL ({len(snippets[0]['content'])} chars).")
    elif retrieval_mode == "tavily_live" and snippets:
        trace.append(f"[Stage 2/4] Docs Retrieval: Tavily returned {len(snippets)} official doc snippet(s).")
    elif retrieval_mode == "no_tavily_key":
        trace.append("[Stage 2/4] Docs Retrieval: TAVILY_API_KEY not set; skipping live web search.")
    else:
        trace.append(f"[Stage 2/4] Docs Retrieval: No snippets collected ({retrieval_mode}); continuing safely.")

    # Step 3: Structured LLM Synthesis
    prompt = _compose_prompt(app_name, use_case, catalog_info, snippets)
    mode = "fallback"
    guide: Optional[OAuthGuide] = None

    has_gemini = bool(os.environ.get("GEMINI_API_KEY", "").strip())
    has_openai = bool(os.environ.get("OPENAI_API_KEY", "").strip())

    if has_gemini or has_openai:
        try:
            raw_json = await _call_gemini(prompt) if has_gemini else await _call_openai(prompt)
            provider = "Gemini" if has_gemini else "OpenAI"
            if raw_json:
                guide = _normalize_guide_payload(raw_json, query, catalog_info, snippets)
                mode = "live"
                trace.append(f"[Stage 3/4] LLM Synthesis: {provider} Structured Output validated against OAuthGuide.")
        except Exception as exc:
            trace.append(f"[Stage 3/4] LLM Synthesis: External LLM call failed ({type(exc).__name__}); falling back.")
    else:
        trace.append("[Stage 3/4] LLM Synthesis: No GEMINI_API_KEY or OPENAI_API_KEY set; using heuristic blueprint.")

    # Step 4: Validation & Graceful Fallback
    if guide is None:
        guide = _build_heuristic_fallback(query, use_case, catalog_info, snippets)
        mode = "fallback"
        trace.append("[Stage 4/4] Validation & Fallback: Heuristic OAuthGuide validated with [Needs Live Verification] tags.")
    else:
        trace.append("[Stage 4/4] Validation & Fallback: Live OAuthGuide passed Pydantic v2 validation.")

    return {
        "trace": trace,
        "guide": guide.model_dump(mode="json"),
        "mode": mode,
    }
