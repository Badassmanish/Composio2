"""Provider documentation retrieval.

Two jobs: work out which URLs are the provider's own developer docs for an app,
then fetch them and hand back clean text. Deliberately keyless — the app has to
be able to answer for an app nobody has heard of before, on a deployment with no
search API configured. If a Tavily key *is* configured we use it to find the docs
faster, but it is an optimisation, not a dependency.
"""

from __future__ import annotations

import asyncio
import html as _html
import os
import re
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin, urlparse

import httpx

UA = "ComposioOAuthCompass/2.0 (+take-home research agent)"
MAX_PAGE_CHARS = 40_000

# Curated seeds for apps we expect people to type. A seed that has moved is
# caught at fetch time and the crawler falls back to the app's own homepage.
DOC_SEEDS: Dict[str, List[str]] = {
    "github": ["https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app"],
    "linear": ["https://linear.app/developers/oauth-2-0-authentication"],
    "notion": ["https://developers.notion.com/docs/authorization"],
    "slack": ["https://docs.slack.dev/authentication/installing-with-oauth", "https://docs.slack.dev/slack-marketplace/slack-marketplace-review-guide"],
    "google": ["https://developers.google.com/identity/protocols/oauth2/web-server", "https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification"],
    "gmail": ["https://developers.google.com/identity/protocols/oauth2"],
    "hubspot": ["https://developers.hubspot.com/docs/api/oauth-quickstart-guide"],
    "salesforce": ["https://developer.salesforce.com/docs/atlas.en-us.sfdx_dev.meta/sfdx_dev/sfdx_dev_auth_connected_app.htm", "https://developer.salesforce.com/docs/atlas.en-us.api_rest.meta/api_rest/intro_oauth_and_connected_apps.htm"],
    "jira": ["https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/", "https://developer.atlassian.com/platform/marketplace/"],
    "atlassian": ["https://developer.atlassian.com/cloud/jira/platform/oauth-2-3lo-apps/"],
    "zendesk": ["https://developer.zendesk.com/documentation/ticketing/working-with-oauth/creating-and-using-oauth-tokens-with-the-api"],
    "figma": ["https://www.figma.com/developers/api#oauth2"],
    "airtable": ["https://airtable.com/developers/web/guides/oauth-integrations"],
    "asana": ["https://developers.asana.com/docs/oauth"],
    "dropbox": ["https://developers.dropbox.com/oauth-guide"],
    "box": ["https://developer.box.com/guides/authentication/oauth2/", "https://developer.box.com/guides/applications/"],
    "discord": ["https://discord.com/developers/docs/topics/oauth2"],
    "zoom": ["https://developers.zoom.us/docs/integrations/oauth/"],
    "microsoft": ["https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow"],
    "teams": ["https://learn.microsoft.com/en-us/microsoftteams/platform/authentication/authentication"],
    "shopify": ["https://shopify.dev/docs/apps/auth/oauth", "https://shopify.dev/docs/apps/launch/shopify-app-store/best-practices"],
    "stripe": ["https://docs.stripe.com/connect/oauth-reference"],
    "quickbooks": ["https://developer.intuit.com/app/developer/qbo/docs/develop/authentication-and-authorization/oauth-2.0"],
    "intuit": ["https://developer.intuit.com/app/developer/qbo/docs/develop/authentication-and-authorization/oauth-2.0"],
    "twitter": ["https://docs.x.com/fundamentals/authentication/oauth-2-0/authorization-code", "https://developer.x.com/en/developer-terms/more-on-restricted-use-cases"],
    "x": ["https://docs.x.com/fundamentals/authentication/oauth-2-0/authorization-code", "https://developer.x.com/en/developer-terms/more-on-restricted-use-cases"],
    "linkedin": ["https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow"],
    "trello": ["https://developer.atlassian.com/cloud/trello/guides/rest-api/authorization/"],
    "calendly": ["https://developer.calendly.com/docs/authentication/creating-an-oauth-app"],
    "intercom": ["https://developers.intercom.com/docs/build-an-integration/learn-more/authentication/setting-up-oauth"],
    "monday": ["https://developer.monday.com/apps/docs/oauth"],
    "pipedrive": ["https://developers.pipedrive.com/docs/api/v1/Oauth"],
    "xero": ["https://developer.xero.com/documentation/guides/oauth2/auth-flow/"],
    "docusign": ["https://developers.docusign.com/platform/auth/authcode/", "https://developers.docusign.com/platform/go-live/"],
    "facebook": ["https://developers.facebook.com/docs/facebook-login/guides/advanced/manual-flow/", "https://developers.facebook.com/docs/app-review"],
    "meta": ["https://developers.facebook.com/docs/facebook-login/guides/advanced/manual-flow/", "https://developers.facebook.com/docs/app-review"],
    "instagram": ["https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login"],
    "gitlab": ["https://docs.gitlab.com/ee/api/oauth2.html"],
    "bitbucket": ["https://developer.atlassian.com/cloud/bitbucket/oauth-2/"],
    "clickup": ["https://developer.clickup.com/docs/authentication"],
    "confluence": ["https://developer.atlassian.com/cloud/confluence/oauth-2-3lo-apps/"],
    "jira-service-management": ["https://developer.atlassian.com/cloud/jira/service-desk/oauth-2-3lo-apps/"],
    "zoho": ["https://www.zoho.com/accounts/protocol/oauth.html"],
    "freshdesk": ["https://developers.freshdesk.com/api/#authentication"],
    "servicenow": ["https://www.servicenow.com/docs/bundle/xanadu-platform-security/page/integrate/authentication/concept/oauth-inbound-authentication.html"],
    "snowflake": ["https://docs.snowflake.com/en/user-guide/oauth-intro"],
    "workday": ["https://community.workday.com/sites/default/files/file-hosting/productionapi/oauth/oauth.html"],
    "greenhouse": ["https://developers.greenhouse.io/harvest.html#authentication"],
    "lever": ["https://github.com/lever/postings-api"],
    "twilio": ["https://www.twilio.com/docs/usage/api"],
    "webflow": ["https://developers.webflow.com/data/docs/oauth"],
    "canvas": ["https://canvas.instructure.com/doc/api/file.oauth.html"],
    "google-drive": ["https://developers.google.com/workspace/drive/api/guides/about-auth"],
    "google-calendar": ["https://developers.google.com/workspace/calendar/api/auth"],
    "datadog": ["https://docs.datadoghq.com/account_management/org_settings/oauth_clients/"],
    "gusto": ["https://docs.gusto.com/embedded-payroll/docs/oauth2"],
    "ramp": ["https://docs.ramp.com/developer-api/v1/authorization"],
    "deel": ["https://developer.deel.com/docs/authentication"],
    "servicenow": ["https://www.servicenow.com/docs/bundle/xanadu-platform-security/page/integrate/authentication/concept/oauth-inbound-authentication.html"],

}

DOC_HOST_HINTS = (
    "developer.", "developers.", "docs.", "api.", "platform.", "learn.", "help.", "developer.",
)
LINK_KEYWORDS = re.compile(
    r"(oauth|authoriz|authentication|create.*app|app.*registration|register.*app|app.*review|"
    r"verification|publish|distribution|marketplace)",
    re.IGNORECASE,
)


def _clean_text(raw: str) -> str:
    cleaned = re.sub(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", raw, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = _html.unescape(cleaned)
    return re.sub(r"[ \t\r\f\v]+", " ", cleaned)


AUTH_ENDPOINT_PATH = re.compile(r"/(?:[\w.-]+/){0,4}(?:oauth2?|dialog/oauth|services/oauth2)/(?:v\d+/)?authoriz\w*", re.IGNORECASE)


def extract_page(raw: str, url: str) -> Dict[str, Any]:
    title_match = re.search(r"<title[^>]*>(.*?)</title>", raw, flags=re.IGNORECASE | re.DOTALL)
    title = _html.unescape(re.sub(r"\s+", " ", title_match.group(1))).strip() if title_match else url
    text = _clean_text(raw)
    text = re.sub(r"\n{2,}", "\n", text)
    auth_links = []
    for match in re.finditer(r'href="([^"#]+)"', raw, flags=re.IGNORECASE):
        href = _html.unescape(match.group(1))
        if AUTH_ENDPOINT_PATH.search(href):
            absolute = urljoin(url, href)
            if absolute not in auth_links:
                auth_links.append(absolute)
    return {
        "url": url,
        "is_docs": is_docs_page(url) and not is_login_wall({"text": text}),
        "title": title[:200],
        "text": text[:MAX_PAGE_CHARS],
        "raw_len": len(raw),
        "auth_links": auth_links[:6],
    }


def _links(raw: str, base: str) -> List[Dict[str, str]]:
    out = []
    for match in re.finditer(r'<a\s[^>]*href="([^"#]+)"[^>]*>(.*?)</a>', raw, flags=re.IGNORECASE | re.DOTALL):
        href = _html.unescape(match.group(1))
        label = _html.unescape(re.sub(r"<[^>]+>", " ", match.group(2)))
        label = re.sub(r"\s+", " ", label).strip()
        if not href.startswith(("http://", "https://", "/")):
            continue
        out.append({"url": urljoin(base, href), "label": label[:120]})
    return out


async def fetch_page(client: httpx.AsyncClient, url: str) -> Optional[Dict[str, Any]]:
    try:
        response = await client.get(url, headers={"User-Agent": UA, "Accept": "text/html"})
        if response.status_code != 200:
            return {"url": str(response.url), "status": response.status_code, "title": "", "text": "", "raw_len": 0}
        page = extract_page(response.text, str(response.url))
        page["status"] = 200
        return page
    except Exception as exc:  # noqa: BLE001 - network shape varies wildly
        return {"url": url, "status": None, "title": "", "text": "", "error": type(exc).__name__, "raw_len": 0}


DOCS_HOST_HINTS = ("developer.", "developers.", "docs.", "api.", "platform.", "learn.", "help.", "support.", "developer")
DOCS_PATH_HINTS = ("/docs/", "/api/", "/developer", "/oauth", "/reference", "/guides/", "/documentation")


LOGIN_WALL = re.compile(
    r"(sign in to (continue|view|read)|log in to (continue|view|read)|please sign in|"
    r"you must be logged in|access denied|request access)",
    re.IGNORECASE,
)


def is_login_wall(page: Dict[str, Any]) -> bool:
    """A docs page behind a login returns a shell, not documentation.

    Reading it would mean quoting a sign-in form, so we treat it as unreadable and
    say so, rather than extracting requirements from whatever chrome is left.
    """
    text = (page.get("text") or "").strip()
    if len(text) < 400:
        return True
    return bool(LOGIN_WALL.search(text[:1500]))


def is_docs_page(url: str) -> bool:
    """A page counts as documentation only if the host or path says so.

    Marketing pages are the main source of confident nonsense: they mention OAuth
    in passing, they are not the provider's requirements, and quoting them makes a
    guide look sourced while saying nothing.
    """
    low = url.lower()
    host = urlparse(low).netloc
    if any(hint in host for hint in DOCS_HOST_HINTS):
        return True
    return any(hint in low for hint in DOCS_PATH_HINTS)


def _host_of(url: str) -> str:
    return urlparse(url).netloc.lower()


def guess_homepages(app: str) -> List[str]:
    slug = re.sub(r"[^a-z0-9]", "", app.lower())
    return [f"https://{slug}.com", f"https://{slug}.io", f"https://{slug}.app", f"https://www.{slug}.com"]


async def resolve_docs(query: str) -> Dict[str, Any]:
    """Work out which pages to read for an app, without a search API."""
    from backend.catalog import slugify_app

    slug = slugify_app(query)
    is_url = query.startswith(("http://", "https://"))
    trace: List[str] = []
    seeds: List[str] = []
    if is_url:
        seeds.append(query)
    seeds.extend(DOC_SEEDS.get(slug, []))
    if not seeds:
        seeds.extend(guess_homepages(query))
        trace.append(f"No curated docs seed for '{slug}'; probing the app's own domain.")
    else:
        trace.append(f"Docs seed found for '{slug}' ({len(DOC_SEEDS.get(slug, [])) or 1} URL).")

    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        pages = await asyncio.gather(*[fetch_page(client, url) for url in seeds[:2]])
        live = [p for p in pages if p and p.get("status") == 200 and p.get("text")]
        if not live and not is_url:
            # Seed moved or app unknown: crawl the homepage for a developer link.
            homes = await asyncio.gather(*[fetch_page(client, url) for url in guess_homepages(query)[:2]])
            home = next((h for h in homes if h and h.get("status") == 200 and h.get("text")), None)
            if home:
                trace.append(f"Homepage reachable at {home['url']}; looking for a developer docs link.")
                candidates = [
                    link for link in _links(home.get("raw", "") or "", home["url"])
                    if any(hint in _host_of(link["url"]) or hint in link["label"].lower() for hint in ("developer", "docs", "api", "platform"))
                ]
                # raw html is not kept on the page dict; re-fetch with links
                extra = await _crawl_for_oauth(client, home["url"], trace)
                live.extend(extra)
                if candidates and not extra:
                    for link in candidates[:2]:
                        page = await fetch_page(client, link["url"])
                        if page and page.get("status") == 200:
                            live.append(page)

        # One level deeper: pull OAuth/app-registration pages linked from a seed.
        if live:
            deeper = await _crawl_for_oauth(client, live[0]["url"], trace)
            known = {p["url"] for p in live}
            live.extend([p for p in deeper if p["url"] not in known])
            if len(live) == 1:
                llms_url = await discover_via_llms_txt(client, live[0]["url"])
                if llms_url:
                    page = await fetch_page(client, llms_url)
                    if page and page.get("status") == 200:
                        live.append(page)
                        trace.append(f"Found the provider's docs index (llms.txt) and followed it to {llms_url}.")

    # If what we hold is marketing pages with no OAuth language, try the usual
    # developer subdomains before giving up. This is the difference between a
    # useful guide for an obscure app and a page of nothing.
    if not any("oauth" in (p.get("text") or "").lower() for p in live if p):
        root = None
        for page in live:
            netloc = urlparse(page.get("url", "")).netloc.lower()
            if netloc:
                root = ".".join(netloc.split(".")[-2:])
                break
        if root:
            candidates = [f"https://developer.{root}/", f"https://developers.{root}/", f"https://docs.{root}/", f"https://api.{root}/"]
            async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
                found = await asyncio.gather(*[fetch_page(client, url) for url in candidates])
            hits = [p for p in found if p and p.get("status") == 200 and "oauth" in (p.get("text") or "").lower()]
            if hits:
                trace.append(f"No OAuth language on the pages read; developer subdomain {_host_of(hits[0]['url'])} has it.")
                live = hits[:2] + live
            else:
                trace.append("No OAuth language on the pages read, and no developer subdomain answered with any.")

    # Deduplicate, keep order, cap at 4 pages.
    seen = set()
    final: List[Dict[str, Any]] = []
    for page in live:
        if not page or page["url"] in seen:
            continue
        seen.add(page["url"])
        final.append(page)
    final = final[:4]
    trace.append(f"Reading {len(final)} page(s): " + ", ".join(_host_of(p["url"]) for p in final) if final else "No provider documentation page could be fetched.")
    return {"app": query, "slug": slug, "pages": final, "trace": trace}


async def discover_via_llms_txt(client: httpx.AsyncClient, docs_url: str) -> Optional[str]:
    """Many documentation sites publish /llms.txt: a plain index of their pages.

    When it exists it is the cheapest way to find the OAuth page on a site whose
    navigation we cannot crawl, so we use it before falling back to guessing.
    """
    parsed = urlparse(docs_url)
    for candidate in (f"{parsed.scheme}://{parsed.netloc}/llms.txt", f"{parsed.scheme}://{parsed.netloc}/docs/llms.txt"):
        try:
            response = await client.get(candidate, headers={"User-Agent": UA})
        except Exception:
            continue
        if response.status_code != 200 or "oauth" not in response.text.lower():
            continue
        for line in response.text.splitlines():
            if "oauth" in line.lower() and "http" in line:
                match = re.search(r"(https?://[^\s)]+)", line)
                if match:
                    return match.group(1)
    return None


async def _crawl_for_oauth(client: httpx.AsyncClient, url: str, trace: List[str]) -> List[Dict[str, Any]]:
    """Fetch a page's HTML and follow up to two OAuth-shaped links from it."""
    try:
        response = await client.get(url, headers={"User-Agent": UA, "Accept": "text/html"})
    except Exception:
        return []
    if response.status_code != 200:
        return []
    base = str(response.url)
    root = ".".join(urlparse(base).netloc.lower().split(".")[-2:])
    links = [
        link for link in _links(response.text, base)
        if ".".join(urlparse(link["url"]).netloc.lower().split(".")[-2:]) == root
    ]
    ranked = []
    for link in links:
        score = 0
        blob = (link["url"] + " " + link["label"]).lower()
        if "oauth" in blob:
            score += 3
        if "authoriz" in blob:
            score += 2
        if "app" in blob and ("creat" in blob or "regist" in blob or "setup" in blob):
            score += 2
        if "review" in blob or "verif" in blob or "publish" in blob:
            score += 2
        if score and link["url"].startswith("http"):
            ranked.append((score, link["url"]))
    ranked.sort(reverse=True)
    out = []
    for _score, link_url in ranked[:2]:
        if link_url == base:
            continue
        page = await fetch_page(client, link_url)
        if page and page.get("status") == 200 and page.get("text"):
            out.append(page)
    if out:
        trace.append(f"Followed {len(out)} OAuth-related link(s) from {_host_of(base)}.")
    return out


async def tavily_search(query: str, max_results: int = 3) -> List[str]:
    """Optional: use Tavily when a key is configured. Never required."""
    key = os.environ.get("TAVILY_API_KEY", "").strip()
    if not key:
        return []
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": key,
                    "query": f"{query} OAuth app setup developer documentation",
                    "search_depth": "basic",
                    "max_results": max_results,
                },
            )
            response.raise_for_status()
            data = response.json()
        return [item["url"] for item in data.get("results", []) if item.get("url")]
    except Exception:
        return []
