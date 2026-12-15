"""Input resolution (S7, S6) and docs discovery.

A run starts with either an app name or a pasted documentation URL.

* A pasted URL is S7: the canonical app and root docs host are extracted from it
  and the URL is fetched directly, before any routing. The URL also passes the
  policy gateway first, because a pasted URL is untrusted input.
* A name resolves against the seed list, then against the app's own domain. If
  nothing authoritative answers, the run terminates at S6 and echoes the input -
  it never guesses the nearest brand name.

Discovery is a bounded crawl: seeds first, then the app's homepage links, then
OAuth-shaped links from the first page that read, then ``llms.txt``. At most six
pages, four at a time, each with a 3s budget. Whatever happens, every URL tried
lands in ``DocsRead.attempts``.
"""

from __future__ import annotations

import html as _html
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Sequence, Tuple
from urllib.parse import urljoin, urlparse

from .contracts import AppIdentity, AttemptedURL, DocsRead, FetchedPage
from .fetch import Fetcher
from .policy import PolicyViolation, check_url, is_docs_host, registrable_domain
from .research import search, tavily_extract
from .steps import markdown_to_html
from .seeds import by_slug, composio_slug, extra_domains, seed_docs

MAX_PAGES = 6
MAX_WORKERS = 4

# Links we must never follow: API endpoints, login walls and asset files are not
# documentation, and fetching them only adds noise to the attempted-URL list.
NOT_A_DOC_PAGE = re.compile(
    r"(/(?:v\d+|api/v\d+|oauth2?/login|login|logout|signin|sign-in|token|authorize|callback|"
    r"register|account|dashboard)(?:/|\?|$)|\.(?:js|css|png|jpe?g|svg|gif|ico|woff2?|xml|json)$)",
    re.IGNORECASE,
)

LINK_KEYWORDS = re.compile(
    r"(oauth|authoriz|authentication|create.{0,12}app|register.{0,12}app|app.{0,12}review|"
    r"verification|publish|distribution|marketplace|getting-started|quickstart)",
    re.IGNORECASE,
)
_HREF = re.compile(r"<a\s[^>]*href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", re.IGNORECASE | re.DOTALL)


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def parse_input(raw: str) -> Dict[str, object]:
    text = (raw or "").strip()
    is_url = bool(re.match(r"^https?://", text, re.IGNORECASE))
    if is_url:
        host = (urlparse(text).hostname or "").lower()
        root = registrable_domain(host)
        label = root.split(".")[0]
        return {
            "kind": "url",
            "url": text,
            "host": host,
            "domain": root,
            "slug": slugify(label),
            "name": label.replace("-", " ").title(),
        }
    slug = slugify(text)
    return {"kind": "name", "slug": slug, "name": text}


_DEV_SIGNAL = re.compile(r"\b(oauth|api docs|developer|documentation|sdk|client id|integration)\b", re.IGNORECASE)


def _developer_signal(page: FetchedPage) -> int:
    """How much a candidate homepage looks like a company with an API to connect to."""
    text = f"{page.title} {getattr(page, 'text', '')[:4000]}"
    hits = len(set(match.group(0).lower() for match in _DEV_SIGNAL.finditer(text)))
    return min(hits, 4)


def _docs_host_live(domain: str, fetcher: Optional[Fetcher]) -> bool:
    """Does this domain serve developer documentation somewhere obvious?

    A marketing site and a docs site can both answer 200 for a name, and the one
    that answers first is often the wrong company (tally.ai vs tally.so,
    cloudflare.ai vs cloudflare.com). A live docs or developers host is the
    cheapest honest signal that this is the company with an API to connect to.
    """
    if fetcher is None or not domain:
        return False
    for host in (f"developers.{domain}", f"docs.{domain}"):
        try:
            _attempt, page = fetcher.fetch(f"https://{host}")
        except Exception:  # noqa: BLE001 - a probe that fails is simply not a docs host
            continue
        if page is not None and page.prose_chars > 300:
            return True
    return False


def resolve(raw: str, fetcher: Optional[Fetcher] = None) -> Tuple[AppIdentity, List[str], List[AttemptedURL]]:
    """Return the identity, the docs URLs to try, and any attempts made resolving."""
    parsed = parse_input(raw)
    attempts: List[AttemptedURL] = []

    if parsed["kind"] == "url":
        url = str(parsed["url"])
        identity = AppIdentity(
            raw_input=raw,
            input_kind="url",
            name=str(parsed["name"]),
            slug=str(parsed["slug"]),
            canonical_domain=str(parsed["domain"]),
            docs_hosts=[str(parsed["host"])],
            allowed_roots=_roots(str(parsed["domain"]), [url], extra_domains(str(parsed["slug"]))),
            normalized_from="S7",
            resolved=True,
            note=f"pasted URL normalized to app '{parsed['name']}' on {parsed['domain']}",
        )
        try:
            check_url(url)
        except PolicyViolation as exc:
            attempts.append(AttemptedURL(url=url, outcome="policy_blocked", detail=exc.reason))
            identity.resolved = False
            identity.note = f"pasted URL refused by the policy gateway: {exc.reason}"
            return identity, [], attempts
        return identity, [url], attempts

    slug = str(parsed["slug"])
    seed = by_slug(slug)
    if seed is not None:
        seed_urls = seed_docs(seed.slug)
        return (
            AppIdentity(
                raw_input=raw,
                input_kind="name",
                name=seed.name,
                slug=seed.slug,
                canonical_domain=seed.domain,
                docs_hosts=[seed.domain],
                allowed_roots=_roots(seed.domain, seed_urls, extra_domains(seed.slug)),
                resolved=True,
            ),
            seed_urls,
            attempts,
        )

    # Unknown name: is there an app on the obvious domains?
    if fetcher is None:
        return (
            AppIdentity(raw_input=raw, input_kind="name", name=str(parsed["name"]), slug=slug),
            [],
            attempts,
        )
    # More than one company can own the name on a different ending, and the first
    # one that answers is often the wrong company. Collect the ones that answer,
    # then prefer the site that actually documents an API or an OAuth app.
    candidates: List[Tuple[int, str, FetchedPage, AttemptedURL]] = []
    answered: Optional[Tuple[str, AttemptedURL]] = None
    for rank, domain in enumerate((f"{slug}.com", f"{slug}.io", f"{slug}.so", f"{slug}.dev", f"{slug}.ai", f"{slug}.app", f"{slug}.co")):
        try:
            attempt, page = fetcher.fetch(f"https://{domain}")
        except Exception as exc:  # noqa: BLE001 - an unresolvable probe is not a crash
            attempts.append(
                AttemptedURL(url=f"https://{domain}", outcome="blocked", detail=f"{type(exc).__name__}: {exc}")
            )
            continue
        attempts.append(attempt)
        if page is None and attempt.status_code == 200:
            # A bot wall in front of the real site is not "no such app". Read it
            # through the extract, which renders it from Tavily's side.
            for url, (text, markdown) in tavily_extract([f"https://{domain}"]).items():
                page = FetchedPage(
                    url=url,
                    title=url,
                    text=text,
                    prose_chars=len(text),
                    text_url=url,
                    tier="discovery",
                    is_docs_host=True,
                    raw=markdown_to_html(markdown),
                )
        if page is not None and page.prose_chars > 200:
            candidates.append((rank, domain, page, attempt))
        elif page is None and attempt.status_code == 200:
            # The homepage is a JS shell, but the company answered. Keep it as a
            # candidate so a live docs host on that domain can still win.
            candidates.append(
                (
                    rank,
                    domain,
                    FetchedPage(url=f"https://{domain}", title=domain, prose_chars=300),
                    attempt,
                )
            )
        # A host that answers but renders client-side still proves the app exists.
        # Treating that as "no such app" would be a false S6; it is an unreadable
        # docs surface, which is what S4 is for.
        # A host proves the app exists only by answering something other than
        # "no such page": a 403, a robots refusal, a rendered shell. A 404 means
        # the domain is someone else's parking page, not this app.
        proves_existence = attempt.outcome == "robots_disallowed" or (
            attempt.status_code is not None and attempt.status_code not in (404, 410)
        )
        if answered is None and proves_existence:
            answered = (domain, attempt)

    if candidates:
        # More than one company can own the name. The winner is the one that
        # actually serves developer documentation, not the one that answers first:
        # a live docs/developers host beats a marketing site, then the site that
        # talks about OAuth, API or MCP beats one that does not.
        scored = []
        for rank, domain, page, attempt in candidates:
            docs_live = _docs_host_live(domain, fetcher)
            scored.append((rank, domain, page, attempt, docs_live))
        def _stays_on_domain(item) -> bool:
            # A candidate that redirects to another host is that host's page: the
            # domain that keeps its own homepage is the one that owns the name.
            host = (urlparse(item[2].url).hostname or "").lower()
            return host == item[1] or host == "www." + item[1]

        scored.sort(key=lambda item: (not item[4], not _stays_on_domain(item), -_developer_signal(item[2]), item[0]))
        _rank, domain, page, _attempt, _docs_live = scored[0]
        return (
            AppIdentity(
                raw_input=raw,
                input_kind="name",
                name=_title_from_page(page, str(parsed["name"])),
                slug=slug,
                canonical_domain=domain,
                docs_hosts=[domain],
                allowed_roots=_roots(domain, seed_docs(slug), extra_domains(slug)),
                resolved=True,
                note=f"resolved by domain probe to {domain}",
            ),
            seed_docs(slug),
            attempts,
        )

    if answered is not None:
        domain, attempt = answered
        return (
            AppIdentity(
                raw_input=raw,
                input_kind="name",
                name=str(parsed["name"]).title(),
                slug=slug,
                canonical_domain=domain,
                docs_hosts=[domain],
                allowed_roots=_roots(domain, seed_docs(slug), extra_domains(slug)),
                resolved=True,
                note=f"the app's domain answered at {domain} ({attempt.outcome}) but no readable docs were served",
            ),
            seed_docs(slug),
            attempts,
        )
    return (
        AppIdentity(raw_input=raw, input_kind="name", name=str(parsed["name"]), slug=slug),
        [],
        attempts,
    )


def _roots(canonical_domain: str, seed_urls: Sequence[str], extra: Sequence[str]) -> List[str]:
    """Registrable domains that count as the provider's own, in priority order."""
    roots: List[str] = []
    for candidate in [canonical_domain, *[urlparse(u).hostname or "" for u in seed_urls], *extra]:
        root = registrable_domain(candidate) if candidate else ""
        if root and root not in roots:
            roots.append(root)
    return roots


def _title_from_page(page: FetchedPage, fallback: str) -> str:
    """Prefer the segment of the page title that names the brand.

    "Email & SMS Marketing Platform | Mailchimp" is a tagline plus a brand; taking
    the first segment named the app after its tagline.
    """
    raw_title = page.title or ""
    slug = slugify(fallback)
    for segment in re.split(r"[|\u00b7\u2013\u2014:\-]", raw_title):
        cleaned = segment.strip()
        if not cleaned or len(cleaned) > 30:
            continue
        if slug and slug in slugify(cleaned):
            return cleaned
    first = raw_title.split("|")[0].strip()
    if 2 <= len(first) <= 30 and not any(word in first.lower() for word in ("404", "not found", "error", "&")):
        return first
    return fallback.title() if fallback.islower() else fallback


def _links(page: FetchedPage) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    for href, label_html in _HREF.findall(page.raw or ""):
        href = _html.unescape(href).strip()
        if not href or href.startswith(("mailto:", "tel:", "javascript:")):
            continue
        label = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", label_html)).strip()
        out.append((urljoin(page.url, href), label[:120]))
    return out


def _docs_links(page: FetchedPage, provider_domains: Sequence[str], extra: Sequence[str]) -> List[str]:
    ranked: List[Tuple[int, str]] = []
    for url, label in _links(page):
        if not url.startswith("http"):
            continue
        blob = (url + " " + label).lower()
        if not LINK_KEYWORDS.search(blob):
            continue
        if NOT_A_DOC_PAGE.search(url):
            continue
        if not is_docs_host(url, provider_domains, extra):
            # A docs site on its own domain (docs.composio.dev next to composio.com)
            # is still the provider's docs. Accept it when the host says so and the
            # link itself is about OAuth; the root is adopted once the page reads.
            host = (urlparse(url).hostname or "").lower()
            docs_host = host.startswith("docs.") or host.startswith("developers.") or host.startswith("developer.")
            if not (docs_host and ("oauth" in blob or "authentication" in blob)):
                continue
        score = 0
        if "oauth" in blob:
            score += 3
        if "authoriz" in blob or "authentication" in blob:
            score += 2
        if "review" in blob or "verif" in blob or "marketplace" in blob or "publish" in blob:
            score += 2
        if "create" in blob or "register" in blob or "quickstart" in blob:
            score += 1
        if score:
            ranked.append((score, url))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    seen: List[str] = []
    for _score, url in ranked:
        if url not in seen:
            seen.append(url)
    return seen[:3]


REVIEW_LINK = re.compile(r"(review|verif|approval|marketplace|publish|distribution|listing)", re.IGNORECASE)


def discover_review_pages(
    identity: AppIdentity,
    docs: DocsRead,
    fetcher: Fetcher,
    limit: int = 2,
) -> Tuple[List[FetchedPage], List[AttemptedURL]]:
    """One extra hop to a review or verification page.

    The first pass reads OAuth pages, which explain mechanics. The gate usually
    lives one click away, on a "review" or "verification" page. This hop is
    bounded to two pages and only runs when the gate picture is still empty.
    """
    provider_domains = tuple(identity.allowed_roots or [identity.canonical_domain])
    already = {page.url for page in docs.pages} | {a.url for a in docs.attempts}
    candidates: List[str] = []
    for page in docs.pages:
        for url, label in _links(page):
            blob = (url + " " + label).lower()
            if not REVIEW_LINK.search(blob):
                continue
            if NOT_A_DOC_PAGE.search(url) or url in already:
                continue
            if not is_docs_host(url, provider_domains, ()):
                continue
            if url not in candidates:
                candidates.append(url)
    attempts: List[AttemptedURL] = []
    pages: List[FetchedPage] = []
    for url in candidates[:limit]:
        attempt, page = fetcher.fetch(url, provider_domains=provider_domains)
        attempts.append(attempt)
        if page is not None and page.prose_chars >= 800:
            pages.append(page)
    return pages, attempts


def discover(
    identity: AppIdentity,
    fetcher: Fetcher,
    seeds: Sequence[str] = (),
    extra: Sequence[str] = (),
    budget_seconds: float = 20.0,
) -> DocsRead:
    """Read the provider's docs, or record precisely why we could not."""
    provider_domains = tuple(identity.allowed_roots or [identity.canonical_domain])
    extra_domains_t: tuple = ()
    attempts: List[AttemptedURL] = []
    pages: List[FetchedPage] = []
    tried: set[str] = set()

    def fetch_many(urls: Sequence[str]) -> List[FetchedPage]:
        fresh = [u for u in dict.fromkeys(urls) if u not in tried][:MAX_WORKERS]
        if not fresh:
            return []
        tried.update(fresh)
        with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(fresh))) as pool:
            results = list(
                pool.map(
                    lambda u: fetcher.fetch(u, provider_domains=provider_domains, extra_domains=extra_domains_t),
                    fresh,
                )
            )
        got: List[FetchedPage] = []
        thin: List[str] = []
        # Adopt a docs domain the app links to, so a quote from it is not refused,
        # and mark the page as a docs page: is_docs_host was decided before the
        # domain was adopted, so it has to be recomputed here.
        adopted: List[Tuple[AttemptedURL, FetchedPage]] = []
        for attempt, page in results:
            if page is None:
                adopted.append((attempt, page))
                continue
            host = (urlparse(page.url).hostname or "").lower()
            if host.startswith(("docs.", "developers.", "developer.")):
                root = registrable_domain(host)
                if root and root not in identity.allowed_roots:
                    identity.allowed_roots.append(root)
                page = page.model_copy(update={"is_docs_host": True})
            adopted.append((attempt, page))
        results = adopted
        for attempt, page in results:
            attempts.append(attempt)
            if page is not None and page.prose_chars >= 800:
                got.append(page)
            elif attempt.outcome in ("js_shell", "not_found", "empty", "blocked", "timeout") or (
                page is not None and page.prose_chars < 800
            ):
                # A modern docs portal answers plain HTTP with a JS shell or a 404.
                # Tavily renders the page on its side, which is the only browser we
                # have in a free deployment. Read it there and keep the same URL for
                # citations, so the evidence firewall still applies.
                thin.append(attempt.url)
        if thin:
            extracted = tavily_extract(thin[:3])
            for url, (text, markdown) in extracted.items():
                page = FetchedPage(
                    url=url,
                    title=url,
                    text=text,
                    prose_chars=len(text),
                    text_url=url,
                    tier="discovery",
                    is_docs_host=is_docs_host(url, provider_domains, extra_domains_t),
                    raw=markdown_to_html(markdown),
                )
                got.append(page)
                attempts.append(
                    AttemptedURL(url=url, tier="discovery", status_code=200, outcome="ok", note="read via Tavily extract")
                )
        return got

    seed_urls = [u for u in dict.fromkeys([*seeds]) if u]
    if seed_urls:
        pages.extend(fetch_many(seed_urls[:3]))

    if not pages:
        home_candidates = []
        for domain in provider_domains[:2]:
            home_candidates.extend([f"https://{domain}", f"https://www.{domain}"])
        homes = fetch_many(home_candidates[:2])
        for home in homes:
            links = _docs_links(home, provider_domains, extra_domains_t)
            if links:
                pages.extend(fetch_many(links[:2]))
                break
            pages.append(home) if home.is_docs_host else None

    if pages:
        first = pages[0]
        links = _docs_links(first, provider_domains, extra_domains_t)
        if links:
            pages.extend(fetch_many(links[:2]))

    # The docs are often on a host the homepage never links to. Ask the common
    # shapes directly before concluding there is no docs surface.
    def _looks_like_docs_page(page: FetchedPage) -> bool:
        if not (page.is_docs_host and page.prose_chars > 800):
            return False
        # The marketing homepage is on the same host; it is not a docs page.
        return bool(re.search(r"docs?|oauth|api|developer|reference|sdk", page.url, re.IGNORECASE))

    if not [p for p in pages if _looks_like_docs_page(p)]:
        guesses: List[str] = []
        slug = identity.slug or ""
        for root in [identity.canonical_domain, f"{slug}.dev" if slug else ""]:
            if not root:
                continue
            guesses.extend([f"https://docs.{root}", f"https://docs.{root}/docs/authentication"])
        if slug:
            guesses.append(f"https://{slug}.dev/docs")
        if identity.canonical_domain:
            guesses.append(f"https://developers.{identity.canonical_domain}")
        guesses = [g for g in dict.fromkeys(guesses) if g and g.startswith("http")]
        found = fetch_many(guesses[:4])
        for page in found:
            root = registrable_domain((urlparse(page.url).hostname or ""))
            if root and root not in identity.allowed_roots:
                identity.allowed_roots.append(root)
        pages.extend(found)

    if len([p for p in pages if p.prose_chars > 800]) < 2:
        # llms.txt is the cheapest index a docs site can publish.
        for host in provider_domains[:2]:
            for candidate in (f"https://{host}/llms.txt", f"https://docs.{host}/llms.txt"):
                attempt, body = fetcher.get_text(candidate)
                attempts.append(attempt)
                if body:
                    match = re.search(r"(https?://\S*oauth\S*)", body)
                    if match:
                        pages.extend(fetch_many([match.group(1).rstrip(").,")]))
                    break

    # De-duplicate, keep the docs pages first.
    unique: List[FetchedPage] = []
    seen_urls: set[str] = set()
    for page in sorted(pages, key=lambda p: (not p.is_docs_host, -p.prose_chars)):
        if page.url in seen_urls:
            continue
        seen_urls.add(page.url)
        unique.append(page)
    pages = unique[:MAX_PAGES]

    readable_pages = [p for p in pages if p.is_docs_host and p.prose_chars >= 800]

    if not readable_pages:
        # Nothing on the guessed hosts answered. Ask search for the docs and read
        # the answers through the extract, rather than reporting "no docs surface"
        # for a provider whose docs simply live somewhere else.
        results, _provider, _note = search(f"{identity.name or identity.raw_input} OAuth app developer documentation", timeout=6.0)
        # The docs do not always live on the domain that owns the name: Composio's
        # are on docs.composio.dev while the site is composio.com. Accept a docs
        # host that names the app, and adopt its domain as a legitimate evidence
        # root so a quote from it is not refused later.
        def _looks_like_this_apps_docs(url: str) -> bool:
            host = (urlparse(url).hostname or "").lower()
            if is_docs_host(url, provider_domains, extra_domains_t):
                return True
            if slug and slug not in host:
                return False
            return host.startswith("docs.") or host.startswith("developers.") or host.startswith("developer.")

        candidates = [item["url"] for item in results if _looks_like_this_apps_docs(item["url"])][:3]
        if candidates:
            for url, (text, markdown) in tavily_extract(candidates).items():
                root = registrable_domain(urlparse(url).hostname or "")
                if root and root not in identity.allowed_roots:
                    identity.allowed_roots.append(root)
                pages.append(
                    FetchedPage(
                        url=url,
                        title=url,
                        text=text,
                        prose_chars=len(text),
                        text_url=url,
                        tier="discovery",
                        is_docs_host=is_docs_host(url, provider_domains, extra_domains_t),
                        raw=markdown_to_html(markdown),
                    )
                )
                attempts.append(
                    AttemptedURL(url=url, tier="discovery", status_code=200, outcome="ok", note="found by search, read via Tavily extract")
                )
            readable_pages = [p for p in pages if p.is_docs_host and p.prose_chars >= 800]
    blocking = [
        a
        for a in attempts
        if a.outcome in ("blocked", "cloudflare", "login_wall", "js_shell", "timeout", "redirected_offsite")
    ]
    block_reason = blocking[0].outcome if blocking else None
    if not readable_pages and not block_reason:
        block_reason = "no_docs_surface"

    return DocsRead(
        pages=pages if readable_pages else [],
        attempts=attempts,
        readable=bool(readable_pages),
        block_reason=block_reason,
        browser_tier_used=False,
        browser_tier_reason=fetcher.browser_reason,
    )
