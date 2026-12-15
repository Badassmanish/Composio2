"""Live OAuth endpoint probing.

This is the part that turns "the docs say OAuth 2.0" into evidence. For each app
we try to find its authorization endpoint two ways: from the provider's OAuth
discovery document, and from URLs mentioned in its own docs. Then we call the
authorize endpoint with a client_id that cannot possibly be registered and read
what the server says.

Nothing is created, nothing is authorised, no account is touched: an unregistered
client_id gets rejected before any user or app state is involved. What we learn is
real though - whether the endpoint exists, whether it validates client IDs, and
whether it validates redirect URIs, which is the single most common thing a
developer gets wrong.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import httpx

UA = "ComposioOAuthCompass/2.0 (+take-home research agent)"
PROBE_CLIENT_ID = "composio-oauth-compass-probe"
PROBE_REDIRECT = "https://example.com/oauth/callback"


# Known authorization endpoints for the apps in the library. These are treated as
# hypotheses, not facts: every one is probed, and a hint that no longer resolves is
# reported as a dead URL rather than quietly believed.
AUTHORIZE_HINTS: Dict[str, str] = {
    "github": "https://github.com/login/oauth/authorize",
    "linear": "https://linear.app/oauth/authorize",
    "notion": "https://api.notion.com/v1/oauth/authorize",
    "figma": "https://www.figma.com/oauth",
    "trello": "https://trello.com/1/authorize",
    "calendly": "https://auth.calendly.com/oauth/authorize",
    "discord": "https://discord.com/oauth2/authorize",
    "airtable": "https://airtable.com/oauth2/v1/authorize",
    "asana": "https://app.asana.com/-/oauth_authorize",
    "dropbox": "https://www.dropbox.com/oauth2/authorize",
    "box": "https://account.box.com/api/oauth2/authorize",
    "slack": "https://slack.com/oauth/v2/authorize",
    "hubspot": "https://app.hubspot.com/oauth/authorize",
    "jira": "https://auth.atlassian.com/authorize",
    "atlassian": "https://auth.atlassian.com/authorize",
    "confluence": "https://auth.atlassian.com/authorize",
    "zoom": "https://zoom.us/oauth/authorize",
    "intercom": "https://app.intercom.com/oauth",
    "pipedrive": "https://oauth.pipedrive.com/oauth/authorize",
    "monday": "https://auth.monday.com/oauth2/authorize",
    "stripe": "https://connect.stripe.com/oauth/authorize",
    "salesforce": "https://login.salesforce.com/services/oauth2/authorize",
    "google": "https://accounts.google.com/o/oauth2/v2/auth",
    "gmail": "https://accounts.google.com/o/oauth2/v2/auth",
    "google-drive": "https://accounts.google.com/o/oauth2/v2/auth",
    "google-calendar": "https://accounts.google.com/o/oauth2/v2/auth",
    "linkedin": "https://www.linkedin.com/oauth/v2/authorization",
    "x": "https://x.com/i/oauth2/authorize",
    "twitter": "https://x.com/i/oauth2/authorize",
    "quickbooks": "https://appcenter.intuit.com/connect/oauth2",
    "intuit": "https://appcenter.intuit.com/connect/oauth2",
    "docusign": "https://account.docusign.com/oauth/auth",
    "xero": "https://login.xero.com/identity/connect/authorize",
    "facebook": "https://www.facebook.com/v21.0/dialog/oauth",
    "meta": "https://www.facebook.com/v21.0/dialog/oauth",
    "microsoft": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
    "teams": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
    "gitlab": "https://gitlab.com/oauth/authorize",
    "bitbucket": "https://bitbucket.org/site/oauth2/authorize",
    "zoho": "https://accounts.zoho.com/oauth/v2/auth",
}

DISCOVERY_PATHS = (
    "/.well-known/openid-configuration",
    "/.well-known/oauth-authorization-server",
)

AUTHORIZE_URL_RE = re.compile(
    r"https://[a-zA-Z0-9.\-]+/[^\s\"'<>)\]]{0,160}(?:authoriz|/dialog/oauth)[^\s\"'<>)\]]{0,40}",
    re.IGNORECASE,
)


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def hosts_from_pages(pages: List[Dict[str, Any]]) -> List[str]:
    hosts: List[str] = []
    for page in pages:
        host = urlparse(page.get("url", "")).netloc.lower()
        if not host:
            continue
        # Prefer the API/identity host the docs live under, plus its root domain.
        root = ".".join(host.split(".")[-2:]) if host.count(".") >= 1 else host
        candidates = [host, root, f"api.{root}", f"accounts.{root}", f"auth.{root}", f"login.{root}"]
        for candidate in candidates:
            if candidate and candidate not in hosts:
                hosts.append(candidate)
    return hosts[:6]


RELATIVE_AUTH_RE = re.compile(r"(?<![\w/])(/[\w./-]{0,60}(?:authorize|authorization)[\w./-]{0,30})", re.IGNORECASE)


def _plausible(url: str) -> bool:
    """Reject template URLs and documentation placeholders before probing them."""
    low = url.lower()
    if any(token in url for token in ("{", "}", "<", ">")):
        return False
    if any(token in low for token in ("example.com", "your-app", "your-domain", "your_", "subdomain", "acme")):
        return False
    return low.startswith("https://") and "authoriz" in low


def find_authorize_urls(pages: List[Dict[str, Any]]) -> List[str]:
    found: List[str] = []
    for page in pages:
        for link in page.get("auth_links") or []:
            if link not in found and _plausible(link):
                found.append(link)
        for match in AUTHORIZE_URL_RE.finditer(page.get("text", "")):
            url = match.group(0).rstrip(".,)")
            if url not in found and _plausible(url):
                found.append(url)
        # Relative paths: resolve against the provider's root domain, not the docs host.
        netloc = urlparse(page.get("url", "")).netloc.lower()
        root = ".".join(netloc.split(".")[-2:]) if netloc else ""
        for match in RELATIVE_AUTH_RE.finditer(page.get("text", "")):
            if root:
                url = f"https://{root}{match.group(1)}"
                if url not in found and _plausible(url):
                    found.append(url)
    return found[:5]


async def _discover(client: httpx.AsyncClient, host: str) -> Optional[Dict[str, Any]]:
    for path in DISCOVERY_PATHS:
        url = f"https://{host}{path}"
        try:
            response = await client.get(url, headers={"User-Agent": UA, "Accept": "application/json"})
            if response.status_code == 200:
                try:
                    data = response.json()
                except ValueError:
                    continue
                if isinstance(data, dict) and data.get("authorization_endpoint"):
                    return {"url": url, "data": data}
        except Exception:
            continue
    return None


async def _probe_authorize(client: httpx.AsyncClient, url: str) -> Dict[str, Any]:
    params = {
        "client_id": PROBE_CLIENT_ID,
        "redirect_uri": PROBE_REDIRECT,
        "response_type": "code",
        "scope": "read",
        "state": "compass-probe",
    }
    try:
        response = await client.get(url, params=params, headers={"User-Agent": UA})
    except Exception as exc:  # noqa: BLE001
        return {
            "url": url,
            "method": "GET",
            "status": None,
            "outcome": "unreachable",
            "detail": f"Request failed ({type(exc).__name__}).",
            "checked_at": _now(),
        }

    status = response.status_code
    final = str(response.url)
    body = response.text[:4000]
    error = None
    error_match = re.search(r'"(?:error|error_code)"\s*:\s*"([^"]+)"', body)
    if error_match:
        error = error_match.group(1)
    if error is None:
        param_match = re.search(r"[?&]error=([a-zA-Z0-9_]+)", final)
        if param_match:
            error = param_match.group(1)
    if error is None:
        text_match = re.search(r"error[=\"':\s]+([a-z_]{4,40})", body, re.IGNORECASE)
        if text_match:
            error = text_match.group(1)

    if error in {"invalid_client", "unauthorized_client", "invalid_client_id"}:
        outcome = "endpoint live, unregistered client_id rejected"
        detail = f"HTTP {status}, error={error}. The endpoint exists and validates client IDs."
    elif error in {"redirect_uri_mismatch", "invalid_redirect_uri", "invalid_request", "invalid_scope"}:
        outcome = "endpoint live, request rejected before consent"
        detail = f"HTTP {status}, error={error}. Endpoint exists and validates the request parameters."
    elif status in (200, 302, 303) and "login" in body.lower():
        outcome = "endpoint live, served a sign-in page"
        detail = f"HTTP {status}. Endpoint exists; it renders sign-in before rejecting the probe client."
    elif status == 200:
        outcome = "endpoint live, returned a page"
        detail = f"HTTP {status}. Endpoint responded; response did not name an OAuth error."
    elif status in (401, 403):
        outcome = "endpoint live but gated"
        detail = f"HTTP {status}. Endpoint exists and refuses anonymous probes."
    elif status in (400, 422):
        outcome = "endpoint live, rejected the probe request"
        detail = f"HTTP {status}. The endpoint exists and refused an unregistered client or redirect URI."
    elif status == 404:
        outcome = "no endpoint at this URL"
        detail = "HTTP 404. The URL was mentioned in docs but does not serve an authorize endpoint."
    else:
        outcome = "inconclusive"
        detail = f"HTTP {status}."

    return {
        "url": url,
        "method": "GET",
        "status": status,
        "outcome": outcome,
        "detail": detail,
        "checked_at": _now(),
        "final_url": final[:300],
    }


async def probe_oauth(
    pages: List[Dict[str, Any]],
    authorize_url: Optional[str] = None,
    app_slug: Optional[str] = None,
) -> Dict[str, Any]:
    """Probe discovery documents and authorize endpoints; return probes + trace."""
    probes: List[Dict[str, Any]] = []
    trace: List[str] = []
    hosts = hosts_from_pages(pages)
    hint = AUTHORIZE_HINTS.get((app_slug or "").lower())
    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
        discoveries = await asyncio.gather(*[_discover(client, host) for host in hosts[:4]])
        authorize_candidates: List[str] = []
        if hint:
            authorize_candidates.append(hint)
            trace.append(f"Known authorize endpoint for this app, used as a hypothesis: {hint}")
        for host, found in zip(hosts[:4], discoveries):
            if not found:
                continue
            data = found["data"]
            probes.append(
                {
                    "url": found["url"],
                    "method": "GET",
                    "status": 200,
                    "outcome": "OAuth discovery document published",
                    "detail": (
                        "issuer="
                        + str(data.get("issuer", "?"))
                        + "; scopes_supported="
                        + str(len(data.get("scopes_supported") or []))
                    ),
                    "checked_at": _now(),
                }
            )
            endpoint = data.get("authorization_endpoint")
            if endpoint and endpoint not in authorize_candidates:
                authorize_candidates.append(endpoint)
            trace.append(f"Discovery document found on {host}.")

        if authorize_url and authorize_url not in authorize_candidates:
            authorize_candidates.insert(0, authorize_url)
        for candidate in find_authorize_urls(pages):
            if candidate not in authorize_candidates:
                authorize_candidates.append(candidate)

        if not authorize_candidates:
            # Last resort: try the conventional paths on the hosts we saw. A 404
            # is a real answer too - it tells the developer that page is not there.
            for host in hosts[:2]:
                for path in ("/oauth/authorize", "/oauth2/authorize", "/authorize"):
                    authorize_candidates.append(f"https://{host}{path}")
            trace.append("No endpoint in discovery or docs; trying conventional authorize paths on the docs host.")

        if not authorize_candidates:
            trace.append("No authorization endpoint found in discovery documents or docs.")
            return {"probes": probes, "trace": trace, "authorize_url": None}

        results = await asyncio.gather(*[_probe_authorize(client, url) for url in authorize_candidates[:3]])
        probes.extend(results)
        live = [r for r in results if r["status"] and r["status"] != 404]
        trace.append(
            f"Probed {len(results)} authorize endpoint(s); {len(live)} responded."
            if results
            else "No authorize endpoint could be probed."
        )
    return {"probes": probes, "trace": trace, "authorize_url": authorize_candidates[0] if authorize_candidates else None}
