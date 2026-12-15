"""Zero-key, two-tier docs fetcher.

Tier 1 is plain HTTP with a 3s per-page budget: static docs, and Markdown
variants where the site publishes them (Mintlify-style ``.md`` pages, ``llms.txt``
indexes, ``<link rel=alternate type=text/markdown>``). It covers the large
majority of provider documentation, costs nothing, and needs no browser.

Tier 2 is a sandboxed headless browser for SPA/JS-only portals. It is present as
an interface and **honestly absent** in a free serverless deployment: rather than
pretending, ``browser_tier_status()`` reports why it is unavailable and every
skipped URL is recorded as an ``AttemptedURL`` with outcome
``browser_unavailable``. A caller that runs where Chromium exists (env
``OAUTH_INVESTIGATOR_BROWSER=1`` plus the optional playwright dependency) gets the
real tier; nothing else changes.

Every attempt is recorded, including the failures, because S2 and S4 are defined
by that list.
"""

from __future__ import annotations

import hashlib
import html as _html
import os
import re
import threading
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import httpx

from .contracts import AttemptedURL, FetchedPage
from .policy import PolicyViolation, check_url, is_docs_host

USER_AGENT = "OAuthInvestigator/1.0 (deterministic docs reader; +https://github.com/)"
MAX_BYTES = 400_000
PAGE_TIMEOUT = 3.0

_BLOCK_TAGS = re.compile(
    r"</?(?:p|div|section|article|li|ul|ol|h[1-6]|br|tr|td|th|table|pre|blockquote|dd|dt|figure|figcaption)\b[^>]*>",
    re.IGNORECASE,
)
_SCRIPTISH = re.compile(r"<(script|style|noscript|svg|template)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_MD_HINT = re.compile(
    r"(?:available as Markdown at|markdown_url[\"']?\s*[:=]\s*[\"'])\s*([^\s\"'<>]+)", re.IGNORECASE
)
_MD_LINK = re.compile(
    r"<link[^>]+rel=[\"']alternate[\"'][^>]*type=[\"']text/markdown[\"'][^>]*href=[\"']([^\"']+)[\"']",
    re.IGNORECASE,
)

CLOUDFLARE_MARKERS = (
    "just a moment",
    "attention required",
    "enable javascript and cookies to continue",
    "cf-error-details",
    "checking your browser before accessing",
)
LOGIN_MARKERS = (
    "sign in to continue",
    "you must be signed in",
    "log in to view",
    "please log in",
    "sign in to your account",
)


def _clean_html(raw: str) -> str:
    """HTML to readable prose, keeping block boundaries as newlines.

    Boundaries matter downstream: the extractor rejoins sentences that a tag
    split, so losing the boundary would silently merge two unrelated statements.
    """
    text = _SCRIPTISH.sub(" ", raw)
    text = _BLOCK_TAGS.sub("\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = _html.unescape(text)
    text = text.replace("\u00a0", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def _prose_chars(text: str) -> int:
    return len(re.sub(r"\s+", "", text))


def _title(raw: str, fallback: str) -> str:
    match = _TITLE.search(raw)
    if not match:
        return fallback
    return re.sub(r"\s+", " ", _html.unescape(match.group(1))).strip()[:200]


def classify(status: Optional[int], headers: Dict[str, str], body: str, final_url: str, prose: str) -> str:
    """Turn a response into one of the AttemptKind values."""
    lowered = (body or "").lower()
    if status is None:
        return "timeout"
    if status in (401, 403):
        if any(marker in lowered for marker in CLOUDFLARE_MARKERS) or headers.get("cf-mitigated"):
            return "cloudflare"
        return "blocked"
    if status == 429:
        return "cloudflare"
    if status >= 500:
        return "blocked"
    if status == 404 or status == 410:
        return "not_found"
    if status in (301, 302, 303, 307, 308):
        return "redirected_offsite"
    if any(marker in lowered for marker in CLOUDFLARE_MARKERS):
        return "cloudflare"
    if len(prose) < 600:
        if any(marker in lowered for marker in LOGIN_MARKERS):
            return "login_wall"
        if lowered.count("<script") > 8 or "id=\"__next" in lowered or "data-reactroot" in lowered:
            return "js_shell"
        if len(prose) < 200:
            return "empty"
    if any(marker in lowered for marker in LOGIN_MARKERS) and len(prose) < 1500:
        return "login_wall"
    return "ok"


@dataclass
class CacheEntry:
    value: object
    expires_at: float


class TTLCache:
    """In-process TTL cache. Redis's job, at the scale this runs at.

    The guide asks for a 15-minute cache on the Composio catalog. On a free
    serverless plan there is no Redis and no shared memory, so the cache is
    per-instance and optionally mirrored to a JSON file for the CLI. The effect
    is the same: an idempotent probe repeated inside the window costs nothing.
    """

    def __init__(self, ttl_seconds: int = 900) -> None:
        self.ttl = ttl_seconds
        self._data: Dict[str, CacheEntry] = {}
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    def get(self, key: str):
        with self._lock:
            entry = self._data.get(key)
            if entry and entry.expires_at > time.time():
                self.hits += 1
                return entry.value
            if entry:
                self._data.pop(key, None)
            self.misses += 1
            return None

    def set(self, key: str, value: object) -> None:
        with self._lock:
            self._data[key] = CacheEntry(value=value, expires_at=time.time() + self.ttl)


class RobotsCache:
    """Small robots.txt reader: we honour a blanket Disallow for our user agent."""

    def __init__(self, client: httpx.Client) -> None:
        self._client = client
        self._cache: Dict[str, Tuple[bool, str]] = {}

    def allows(self, url: str) -> Tuple[bool, str]:
        parsed = urlparse(url)
        root = f"{parsed.scheme}://{parsed.netloc}"
        if root not in self._cache:
            allowed, note = True, "no robots.txt"
            try:
                response = self._client.get(f"{root}/robots.txt", timeout=2.0, follow_redirects=True)
                if response.status_code == 200:
                    text = response.text[:20_000]
                    allowed, note = self._evaluate(text, parsed.path or "/")
                else:
                    note = f"robots.txt HTTP {response.status_code}"
            except Exception as exc:  # noqa: BLE001
                note = f"robots.txt unreadable ({exc.__class__.__name__})"
            self._cache[root] = (allowed, note)
        return self._cache[root]

    @staticmethod
    def _evaluate(text: str, path: str) -> Tuple[bool, str]:
        applies = False
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip()
            if not line or ":" not in line:
                continue
            field, _, value = line.partition(":")
            field = field.strip().lower()
            value = value.strip()
            if field == "user-agent":
                applies = value == "*" or "oauthinvestigator" in value.lower()
            elif field == "disallow" and applies and value and path.startswith(value):
                return False, f"robots.txt disallows {value}"
        return True, "robots.txt allows"


def browser_tier_status() -> Tuple[bool, str]:
    """Is the headless-browser tier usable here?

    On a free Vercel function there is no Chromium and no 60s budget, so the
    honest answer is no. We say why, and the reason travels into the artifact.
    """
    if os.environ.get("OAUTH_INVESTIGATOR_BROWSER") != "1":
        return False, (
            "browser tier not available in this deployment: no Chromium binary and a "
            "per-request time limit below a page render. JS-only portals therefore "
            "degrade to S2/S4 with their attempted URLs listed."
        )
    try:
        import playwright  # noqa: F401
    except Exception:
        return False, "browser tier requested but the playwright package is not installed"
    return True, "browser tier enabled"


class Fetcher:
    """Tier-1 fetcher. Deterministic, keyless, every attempt recorded."""

    def __init__(
        self,
        timeout: float = PAGE_TIMEOUT,
        max_bytes: int = MAX_BYTES,
        cache: Optional[TTLCache] = None,
        transport: Optional[httpx.BaseTransport] = None,
        respect_robots: bool = True,
    ) -> None:
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.cache = cache or TTLCache(ttl_seconds=900)
        self.respect_robots = respect_robots
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout, connect=min(2.0, timeout)),
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml,text/markdown;q=0.9,*/*;q=0.8"},
            transport=transport,
        )
        self.robots = RobotsCache(self._client)
        self._browser_ok, self.browser_reason = browser_tier_status()

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "Fetcher":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    # -- raw ---------------------------------------------------------------
    def _get(self, url: str, accept: str) -> Tuple[Optional[int], Dict[str, str], str, str, int, str]:
        """Return (status, headers, body, final_url, bytes_read, error)."""
        try:
            with self._client.stream("GET", url, headers={"Accept": accept}) as response:
                chunks: List[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    chunks.append(chunk)
                    total += len(chunk)
                    if total >= self.max_bytes:
                        break
                body = b"".join(chunks).decode(response.encoding or "utf-8", errors="replace")
                return response.status_code, dict(response.headers), body, str(response.url), total, ""
        except httpx.TimeoutException:
            return None, {}, "", url, 0, "timeout"
        except httpx.ConnectError as exc:
            return None, {}, "", url, 0, f"connect_error:{exc}"
        except httpx.HTTPError as exc:
            return None, {}, "", url, 0, f"http_error:{exc.__class__.__name__}"
        except OSError as exc:  # noqa: BLE001 - sockets, DNS and sandbox limits all land here
            return None, {}, "", url, 0, f"os_error:{exc.__class__.__name__}:{exc}"
        except Exception as exc:  # noqa: BLE001 - the network's failure shapes vary
            return None, {}, "", url, 0, f"{exc.__class__.__name__}:{exc}"

    # -- public ------------------------------------------------------------
    def fetch(
        self,
        url: str,
        *,
        tier: str = "http",
        provider_domains: Tuple[str, ...] = (),
        extra_domains: Tuple[str, ...] = (),
        allow_markdown_variant: bool = True,
    ) -> Tuple[AttemptedURL, Optional[FetchedPage]]:
        started = time.time()

        def attempt(**kwargs) -> AttemptedURL:
            return AttemptedURL(elapsed_ms=int((time.time() - started) * 1000), **kwargs)

        try:
            check_url(url)
        except PolicyViolation as exc:
            outcome = "dns_error" if "DNS resolution failed" in exc.reason else "policy_blocked"
            return attempt(url=url, tier=tier, outcome=outcome, detail=exc.reason), None  # type: ignore[arg-type]

        if self.respect_robots:
            allowed, note = self.robots.allows(url)
            if not allowed:
                return attempt(url=url, tier="robots", outcome="robots_disallowed", detail=note), None

        cached = self.cache.get("page:" + url)
        if cached is not None:
            return cached  # type: ignore[return-value]

        status, headers, body, final_url, size, error = self._get(url, "text/html,application/xhtml+xml")
        if error:
            if error == "timeout":
                outcome = "timeout"
            elif "connect_error" in error:
                outcome = "dns_error"
            elif error.startswith("os_error"):
                outcome = "blocked"
            else:
                outcome = "blocked"
            result = attempt(url=url, tier=tier, outcome=outcome, detail=error, bytes_read=size, final_url=final_url)
            self.cache.set("page:" + url, (result, None))
            return result, None

        prose = _clean_html(body)
        outcome = classify(status, headers, body, final_url, prose)
        if outcome != "ok":
            result = attempt(
                url=url,
                tier=tier,
                status_code=status,
                outcome=outcome,  # type: ignore[arg-type]
                detail=(f"final URL {final_url}" if final_url != url else ""),
                bytes_read=size,
                prose_chars=_prose_chars(prose),
                final_url=final_url,
            )
            self.cache.set("page:" + url, (result, None))
            return result, None

        # Markdown variants: cheaper, cleaner, and often the only server-rendered
        # copy of a client-side docs page.
        if allow_markdown_variant:
            variant = self._markdown_variant(url, body)
            if variant:
                md_status, md_headers, md_body, md_final, md_size, md_error = self._get(
                    variant, "text/markdown,text/plain"
                )
                md_prose = md_body if (md_status == 200 and not md_error) else ""
                if md_prose and _prose_chars(md_prose) > 400:
                    self.cache.set(
                        "page:" + url,
                        (
                            AttemptedURL(
                                url=variant,
                                tier="markdown",
                                status_code=md_status,
                                outcome="ok",
                                detail=f"markdown variant of {url}",
                                bytes_read=md_size,
                                prose_chars=_prose_chars(md_prose),
                                elapsed_ms=int((time.time() - started) * 1000),
                                final_url=md_final,
                            ),
                            FetchedPage(
                                url=final_url or url,
                                title=_title(body, url),
                                text_url=variant,
                                text=md_prose[:120_000],
                                prose_chars=_prose_chars(md_prose),
                                tier="markdown",
                                content_hash=hashlib.sha256(md_prose.encode()).hexdigest()[:16],
                                is_docs_host=is_docs_host(variant, provider_domains, extra_domains),
                                raw=body[:MAX_BYTES],
                            ),
                        ),
                    )
                    return self.cache.get("page:" + url)  # type: ignore[return-value]

        page = FetchedPage(
            url=final_url or url,
            title=_title(body, url),
            text=prose[:120_000],
            prose_chars=_prose_chars(prose),
            tier=tier,  # type: ignore[arg-type]
            content_hash=hashlib.sha256(prose.encode()).hexdigest()[:16],
            is_docs_host=is_docs_host(final_url or url, provider_domains, extra_domains),
            raw=body[:MAX_BYTES],
        )
        result = attempt(
            url=url,
            tier=tier,  # type: ignore[arg-type]
            status_code=status,
            outcome="ok",
            detail="" if final_url == url else f"final URL {final_url}",
            bytes_read=size,
            prose_chars=page.prose_chars,
            final_url=final_url,
        )
        self.cache.set("page:" + url, (result, page))
        return result, page

    @staticmethod
    def _markdown_variant(url: str, body: str) -> Optional[str]:
        match = _MD_HINT.search(body[:200_000])
        if match:
            candidate = match.group(1).strip().rstrip(".,)")
            if candidate.startswith("/"):
                return urljoin(url, candidate)
            if candidate.startswith("http"):
                return candidate
        match = _MD_LINK.search(body[:200_000])
        if match:
            return urljoin(url, match.group(1))
        return None

    def browser_fetch(self, url: str) -> Tuple[AttemptedURL, Optional[FetchedPage]]:
        """Tier 2. Present as a contract, absent as a capability here."""
        if not self._browser_ok:
            return (
                AttemptedURL(
                    url=url,
                    tier="browser",
                    outcome="browser_unavailable",
                    detail=self.browser_reason,
                ),
                None,
            )
        try:  # pragma: no cover - only runs where Chromium is installed
            from playwright.sync_api import sync_playwright

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(args=["--no-sandbox"])
                page = browser.new_page()
                page.goto(url, timeout=15_000, wait_until="domcontentloaded")
                text = page.inner_text("body")
                browser.close()
            return (
                AttemptedURL(url=url, tier="browser", status_code=200, outcome="ok", prose_chars=_prose_chars(text)),
                FetchedPage(url=url, title=url, text=text[:120_000], prose_chars=_prose_chars(text), tier="browser"),
            )
        except Exception as exc:  # noqa: BLE001
            return (
                AttemptedURL(url=url, tier="browser", outcome="blocked", detail=f"browser render failed: {exc}"),
                None,
            )

    def get_text(self, url: str, accept: str = "text/plain") -> Tuple[AttemptedURL, str]:
        """Raw text fetch (llms.txt, robots, .md) with the same accounting."""
        started = time.time()
        try:
            check_url(url)
        except PolicyViolation as exc:
            outcome = "dns_error" if "DNS resolution failed" in exc.reason else "policy_blocked"
            return AttemptedURL(url=url, tier="discovery", outcome=outcome, detail=exc.reason), ""  # type: ignore[arg-type]
        status, headers, body, final_url, size, error = self._get(url, accept)
        if error:
            return (
                AttemptedURL(url=url, tier="discovery", outcome="timeout" if error == "timeout" else "blocked", detail=error),
                "",
            )
        prose = _prose_chars(_clean_html(body)) if "<html" in body[:2000].lower() else _prose_chars(body)
        outcome = classify(status, headers, body, final_url, "x" * prose)
        return (
            AttemptedURL(
                url=url,
                tier="discovery",
                status_code=status,
                outcome=outcome,  # type: ignore[arg-type]
                bytes_read=size,
                prose_chars=prose,
                elapsed_ms=int((time.time() - started) * 1000),
                final_url=final_url,
            ),
            body if status == 200 and outcome == "ok" else "",
        )
