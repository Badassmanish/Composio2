"""Live Composio managed-catalog probe, with zero API keys.

Composio's public toolkit pages state, in machine-readable form:

    - **Auth:** OAUTH2
    - **Composio-managed OAuth available?** Yes

That is the managed-vs-BYO answer, from Composio's own live page, with the probe
timestamp, HTTP status and slug recorded. The JSON API (``backend.composio.dev``)
requires a key, so it is deliberately not used: a reviewer's copy of this tool has
no keys, and a probe that only works with a key would not be a probe.

A 15-minute TTL cache keeps repeated runs cheap (the guide asks for Redis here;
this is the same behaviour with an in-process cache - see docs/DEVIATIONS.md).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional, Tuple

from .contracts import ComposioProbe
from .fetch import Fetcher, TTLCache

TOOLKIT_URL = "https://docs.composio.dev/toolkits/{slug}"
TOOLKIT_MD_URL = "https://docs.composio.dev/toolkits/{slug}.md"

AUTH_LINE = re.compile(r"\*\*Auth:\*\*\s*([^\n]+)", re.IGNORECASE)
MANAGED_LINE = re.compile(r"\*\*Composio-managed OAuth available\?\*\*\s*([^\n]+)", re.IGNORECASE)
MANAGED_HTML = re.compile(
    r"Composio-managed OAuth available[^A-Za-z]{0,40}(Yes|No|N/A|Not available)", re.IGNORECASE
)
AUTH_HTML = re.compile(r"Authentication Details[^A-Za-z]{0,40}((?:[A-Z0-9_]+,?\s*){1,6})")


class ComposioCatalog:
    def __init__(self, fetcher: Fetcher, cache: Optional[TTLCache] = None) -> None:
        self.fetcher = fetcher
        self.cache = cache or TTLCache(ttl_seconds=900)

    def probe(self, app_slug: str, slug_checked: str) -> ComposioProbe:
        cache_key = f"composio:{slug_checked}"
        cached = self.cache.get(cache_key)
        if cached is not None:
            return cached.model_copy(update={"cache_hit": True})  # type: ignore[return-value]

        probe = self._probe_uncached(app_slug, slug_checked)
        self.cache.set(cache_key, probe)
        return probe

    def _probe_uncached(self, app_slug: str, slug_checked: str) -> ComposioProbe:
        checked_at = datetime.now(timezone.utc)
        md_url = TOOLKIT_MD_URL.format(slug=slug_checked)
        attempt, body = self.fetcher.get_text(md_url, accept="text/markdown,text/plain")
        if body:
            auth = AUTH_LINE.search(body)
            managed = MANAGED_LINE.search(body)
            schemes = _schemes(auth.group(1)) if auth else []
            managed_value = _managed(managed.group(1)) if managed else None
            return ComposioProbe(
                app_slug=app_slug,
                slug_checked=slug_checked,
                url=md_url,
                http_status=attempt.status_code,
                managed_oauth=managed_value,
                auth_schemes=schemes,
                checked_at=checked_at,
                note="read from the public toolkit page (markdown variant)",
            )

        html_url = TOOLKIT_URL.format(slug=slug_checked)
        attempt2, page = self.fetcher.fetch(html_url)
        if page is not None:
            managed_match = MANAGED_HTML.search(page.text)
            auth_match = AUTH_HTML.search(page.text)
            return ComposioProbe(
                app_slug=app_slug,
                slug_checked=slug_checked,
                url=html_url,
                http_status=attempt2.status_code,
                managed_oauth=_managed(managed_match.group(1)) if managed_match else None,
                auth_schemes=_schemes(auth_match.group(1)) if auth_match else [],
                checked_at=checked_at,
                note="read from the public toolkit page (HTML)",
            )

        return ComposioProbe(
            app_slug=app_slug,
            slug_checked=slug_checked,
            url=md_url,
            http_status=attempt.status_code,
            managed_oauth=None,
            auth_schemes=[],
            checked_at=checked_at,
            note=(
                f"no Composio toolkit page for '{slug_checked}' "
                f"(markdown {attempt.human_status}, html {attempt2.human_status})"
            ),
        )


def _managed(value: str) -> Optional[bool]:
    lowered = value.strip().lower()
    if lowered.startswith("yes"):
        return True
    if lowered.startswith("no") or "not available" in lowered:
        return False
    if lowered.startswith("n/a"):
        return False
    return None


def _schemes(value: str) -> list[str]:
    cleaned = re.sub(r"[*_`]", "", value)
    parts = [part.strip().upper() for part in re.split(r"[,/|]", cleaned) if part.strip()]
    return [part for part in parts if re.fullmatch(r"[A-Z0-9_]{2,20}", part)]
