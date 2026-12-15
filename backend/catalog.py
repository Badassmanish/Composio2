"""Live Composio managed-OAuth lookup.

The first question a developer actually has is "do I need to register an OAuth
app at all?" Composio's own toolkit docs answer it per app: a toolkit page states
whether a Composio-managed OAuth app is available, and which auth schemes it
supports. We read that page at request time instead of shipping a hand-written
catalog, so the answer cannot drift away from the product.

No API key is required for this: docs.composio.dev serves the toolkit pages
publicly. The documented API (backend.composio.dev/api/v3/toolkits) requires a
key and returns 401 without one, which is why we read the docs surface instead.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import httpx

COMPOSIO_TOOLKIT_URL = "https://docs.composio.dev/toolkits/{slug}"
COMPOSIO_TOOLKITS_INDEX = "https://docs.composio.dev/toolkits"
CACHE_PATH = Path(__file__).resolve().parent / "data" / "composio_catalog_cache.json"
CACHE_TTL_SECONDS = 60 * 60 * 24  # one day
MAX_BYTES = 4_000_000
UA = "ComposioOAuthCompass/2.0 (+take-home research agent)"

MANAGED_MARKERS = (
    "Composio-managed OAuth available",
    "Composio-managed OAuth",
)
SCHEME_RE = re.compile(r"\b(OAUTH2|S2S_OAUTH2|OAUTH1|API_KEY|BEARER_TOKEN|BASIC|JWT|NO_AUTH)\b", re.IGNORECASE)


SLUG_ALIASES = {
    "google": "gmail",
    "x": "twitter",
    "meta": "facebook",
    "atlassian": "jira",
    "microsoft": "outlook",
    "teams": "microsoft_teams",
    "quickbooks": "quickbooks",
}


def slugify_app(value: str) -> str:
    """Turn an app name or URL into a Composio-style toolkit slug."""
    raw = value.strip().lower()
    raw = re.sub(r"^https?://", "", raw)
    raw = raw.split("/")[0]
    for prefix in ("www.", "developer.", "developers.", "docs.", "api.", "app."):
        if raw.startswith(prefix):
            raw = raw[len(prefix):]
    raw = raw.split(".")[0] if raw else raw
    raw = re.sub(r"[^a-z0-9]+", "", raw)
    return raw or "app"


def _read_cache() -> Dict[str, Any]:
    if not CACHE_PATH.exists():
        return {}
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _write_cache(cache: Dict[str, Any]) -> None:
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(cache, indent=2)[:2_000_000], encoding="utf-8")
    except OSError:
        pass


def _strip_tags(raw: str) -> str:
    import html as _html

    cleaned = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", raw, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return _html.unescape(re.sub(r"\s+", " ", cleaned)).strip()


def parse_toolkit_page(raw_html: str) -> Dict[str, Any]:
    """Extract managed-auth status and schemes from a Composio toolkit page."""
    text = _strip_tags(raw_html)
    idx = text.find("Authentication Details")
    window = text[idx: idx + 900] if idx >= 0 else text[:4000]
    managed = any(marker in window for marker in MANAGED_MARKERS)
    schemes = []
    for match in SCHEME_RE.finditer(window):
        value = match.group(1).upper()
        if value not in schemes:
            schemes.append(value)
    # The FAQ copy on the page is the "bring your own app" half of the story.
    byo_idx = text.lower().find("use your own")
    byo_note = text[byo_idx: byo_idx + 320].strip() if byo_idx >= 0 else None
    return {
        "managed_oauth": managed,
        "schemes": schemes,
        "auth_section": window[:600],
        "byo_note": byo_note,
    }


async def fetch_toolkit_page(slug: str, client: httpx.AsyncClient) -> Tuple[Optional[str], Optional[int], Optional[str]]:
    """Fetch a toolkit page, stopping once the auth section is in hand."""
    url = COMPOSIO_TOOLKIT_URL.format(slug=slug)
    try:
        async with client.stream("GET", url, headers={"User-Agent": UA}) as response:
            status = response.status_code
            if status != 200:
                return None, status, url
            chunks = []
            total = 0
            async for chunk in response.aiter_text():
                chunks.append(chunk)
                total += len(chunk)
                joined = "".join(chunks[-3:])
                if "Authentication Details" in joined or total > MAX_BYTES:
                    break
            return "".join(chunks), status, str(response.url)
    except Exception:
        return None, None, url


async def lookup_composio(app: str) -> Dict[str, Any]:
    """Return the live Composio managed-auth verdict for an app."""
    slug = slugify_app(app)
    alias = SLUG_ALIASES.get(slug)
    cache = _read_cache()
    cached = cache.get(slug)
    now = time.time()
    if cached and now - float(cached.get("cached_at", 0)) < CACHE_TTL_SECONDS:
        cached["cache"] = "hit"
        return cached

    checked_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    result: Dict[str, Any] = {
        "slug": slug,
        "found": False,
        "managed_oauth": None,
        "schemes": [],
        "source_url": COMPOSIO_TOOLKIT_URL.format(slug=slug),
        "checked_at": checked_at,
        "note": "",
        "byo_note": None,
        "cache": "miss",
    }
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        raw, status, final_url = await fetch_toolkit_page(slug, client)
        if (status != 200 or not raw) and alias:
            raw, status, final_url = await fetch_toolkit_page(alias, client)
            if status == 200 and raw:
                result["alias_used"] = alias
                result["note"] = f"Composio lists this app under the toolkit slug '{alias}'."
        result["http_status"] = status
        if raw and status == 200:
            parsed = parse_toolkit_page(raw)
            result.update(parsed)
            result["found"] = True
            result["source_url"] = final_url or result["source_url"]
            result["note"] = (
                "Composio provides the OAuth app for this toolkit; no client ID or secret to register."
                if parsed["managed_oauth"]
                else "Composio does not list a managed OAuth app for this toolkit; you register your own."
            )
        else:
            result["note"] = (
                f"No Composio toolkit page for slug '{slug}' (HTTP {status}). "
                "Either the app is not in Composio's catalog yet, or the name differs."
            )

    if result["found"]:
        cache[slug] = dict(result, cached_at=now)
        _write_cache(cache)
    return result


async def catalog_summary() -> Dict[str, Any]:
    """Count toolkit links on the docs index (cheap, cached in-process)."""
    global _SUMMARY
    if _SUMMARY is not None:
        return _SUMMARY
    summary = {"toolkit_links": None, "source_url": COMPOSIO_TOOLKITS_INDEX, "checked_at": None}
    try:
        async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as client:
            response = await client.get(COMPOSIO_TOOLKITS_INDEX, headers={"User-Agent": UA})
            if response.status_code == 200:
                slugs = set(re.findall(r'href="/toolkits/([a-z0-9_-]+)"', response.text))
                summary["toolkit_links"] = len(slugs)
                summary["checked_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    except Exception:
        pass
    _SUMMARY = summary
    return summary


_SUMMARY: Optional[Dict[str, Any]] = None
