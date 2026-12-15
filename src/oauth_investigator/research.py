"""Live research: search, fetch, and a corpus that synthesis is allowed to use.

The search step is a real provider with an honest absence. With a Tavily key
configured, one query returns ranked results across the public web (provider
docs, developer forums, integration write-ups) and we fetch the pages. Without a
key, the search step reports itself unavailable and the corpus is limited to the
pages the pipeline read directly - it never invents results, and the UI says so.

Every source keeps its URL and its text, because synthesis is only allowed to use
what is in here: the verifier checks each claim against the exact source it cites.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit

import httpx

from .contracts import AttemptedURL, FetchedPage
from .fetch import Fetcher, _clean_html

TAVILY_ENDPOINT = "https://api.tavily.com/search"
MAX_SOURCES = 8
MAX_CHARS_PER_SOURCE = 1500


@dataclass
class Source:
    url: str
    title: str
    text: str
    kind: str  # "provider-docs" | "search-result" | "forum" | "writeup"
    is_provider: bool = False

    def as_dict(self) -> Dict[str, object]:
        return {"url": self.url, "title": self.title, "kind": self.kind, "is_provider": self.is_provider}


@dataclass
class Corpus:
    query: str
    sources: List[Source] = field(default_factory=list)
    searched: bool = False
    search_provider: str = "none"
    search_note: str = ""
    attempts: List[AttemptedURL] = field(default_factory=list)

    def urls(self) -> List[str]:
        return [source.url for source in self.sources]

    def text_for(self, url: str) -> str:
        for source in self.sources:
            if source.url == url:
                return source.text
        return ""

    def context_block(self, limit: int = 6000) -> str:
        parts: List[str] = []
        used = 0
        for index, source in enumerate(self.sources, start=1):
            body = source.text[:MAX_CHARS_PER_SOURCE]
            block = f"[S{index}] {source.title}\nURL: {source.url}\nTYPE: {source.kind}\n{body}\n"
            if used + len(block) > limit:
                break
            parts.append(block)
            used += len(block)
        return "\n".join(parts)

    def as_dict(self) -> Dict[str, object]:
        return {
            "query": self.query,
            "searched": self.searched,
            "search_provider": self.search_provider,
            "search_note": self.search_note,
            "sources": [source.as_dict() for source in self.sources],
        }


def tavily_key() -> Optional[str]:
    key = os.environ.get("TAVILY_API_KEY", "").strip()
    return key or None


def search(query: str, timeout: float = 4.0) -> Tuple[List[Dict[str, str]], str, str]:
    """Return (results, provider, note). Never invents results."""
    key = tavily_key()
    if not key:
        return [], "none", "No search provider is configured, so this run read the provider's own docs only."
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(
                TAVILY_ENDPOINT,
                json={
                    "api_key": key,
                    "query": query,
                    "search_depth": "basic",
                    "max_results": 8,
                    "include_answer": False,
                },
            )
        if response.status_code != 200:
            return [], "tavily", f"Tavily returned HTTP {response.status_code}; the run continued on provider docs only."
        data = response.json()
        results = [
            {"url": item.get("url", ""), "title": item.get("title", ""), "content": item.get("content", "")}
            for item in data.get("results", [])
            if item.get("url")
        ]
        return results, "tavily", f"Tavily returned {len(results)} results."
    except Exception as exc:  # noqa: BLE001 - search is an enhancement, not a dependency
        return [], "tavily", f"Tavily failed ({type(exc).__name__}); the run continued on provider docs only."


def classify(url: str, provider_roots: Sequence[str]) -> Tuple[str, bool]:
    host = re.sub(r"^https?://", "", url).split("/")[0].lower()
    is_provider = any(host == root or host.endswith("." + root) for root in provider_roots if root)
    if is_provider:
        return "provider-docs", True
    if any(marker in host for marker in ("stackoverflow", "reddit", "community.", "forum", "discourse")):
        return "forum", False
    if any(marker in host for marker in ("medium.com", "dev.to", "substack", "hashnode", "zenn.dev")):
        return "writeup", False
    return "search-result", False


def build_corpus(
    query: str,
    docs_pages: Sequence[FetchedPage],
    provider_roots: Sequence[str],
    fetcher: Fetcher,
    extra_query: str = "",
) -> Corpus:
    """Provider docs first, then whatever the search surfaces."""
    corpus = Corpus(query=query)
    seen: set[str] = set()

    for page in docs_pages:
        if _normalise_url(page.url) in seen:
            continue
        seen.add(_normalise_url(page.url))
        corpus.sources.append(
            Source(url=page.url, title=page.title or page.url, text=page.text, kind="provider-docs", is_provider=True)
        )

    # A bare app name returns "what is <app>" pages. The research question has to
    # be the developer's question.
    research_query = extra_query or (
        f"{query} OAuth app integration setup developer documentation "
        f"app review approval requirements scopes gotchas"
    )
    results, provider, note = search(research_query)
    corpus.search_provider = provider
    corpus.searched = provider != "none" and bool(results)
    corpus.search_note = note

    for result in results:
        url = result["url"]
        if _normalise_url(url) in seen or len(corpus.sources) >= MAX_SOURCES:
            continue
        kind, is_provider = classify(url, provider_roots)
        attempt, page = fetcher.fetch(url, provider_domains=(), extra_domains=(), allow_markdown_variant=False)
        corpus.attempts.append(attempt)
        if page is not None and page.prose_chars > 400:
            seen.add(_normalise_url(url))
            corpus.sources.append(Source(url=page.url, title=page.title or result["title"], text=page.text, kind=kind, is_provider=is_provider))
        elif result.get("content") and len(result["content"]) > 200:
            # The snippet is still evidence of what the result said, but it is not
            # the page. Keep it labelled as a snippet so synthesis cannot quote it
            # as if it were the source text.
            seen.add(_normalise_url(url))
            corpus.sources.append(
                Source(url=url, title=result.get("title", url), text=result["content"], kind=kind + "-snippet", is_provider=is_provider)
            )
    return corpus


_MD_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_MD_NOISE = re.compile(r"^(#{1,6}\s*|>\s*|\|.*\|$|[-*+]\s+|```.*$|\d+\.\s+)")


def _markdown_to_prose(text: str) -> str:
    """Turn extracted markdown into sentences the evidence firewall can read.

    Tavily returns markdown. The extractor works on prose: headings, table rows,
    bullets and link syntax are page chrome there, and a quote has to be a
    complete sentence. Without this, a page that was read successfully still
    yields nothing quotable.
    """
    lines = []
    for raw in text.splitlines():
        line = _MD_LINK.sub(r"\1", raw).strip()
        line = _MD_NOISE.sub("", line).strip()
        line = line.replace("**", "").replace("__", "").replace("`", "")
        if not line or line.startswith(("---", "===")):
            continue
        lines.append(line)
    return " ".join(lines)


def _normalise_url(url: str) -> str:
    """One page, one source: ignore the www, the trailing slash, the fragment and tracking."""
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path.rstrip("/") or "/"
    query = "&".join(
        part for part in parsed.query.split("&") if part and not part.lower().startswith(("utm_", "ref=", "fbclid"))
    )
    return f"{host}{path}{'?' + query if query else ''}"


TAVILY_EXTRACT_ENDPOINT = "https://api.tavily.com/extract"


def tavily_extract(urls: Sequence[str], timeout: float = 8.0) -> Dict[str, tuple]:
    """Read pages server-side, including pages whose text only exists after JS runs.

    Plain HTTP gets a JS shell or a 404 on a modern docs portal. Tavily renders the
    page on its own side and returns the text, which is the only way to read those
    pages without a browser in the deployment. Returns {url: text}; an empty dict
    means the extract failed and the caller keeps its honest degradation.
    """
    key = tavily_key()
    if not key or not urls:
        return {}
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.post(
                TAVILY_EXTRACT_ENDPOINT,
                json={
                    "api_key": key,
                    "urls": list(urls)[:5],
                    "extract_depth": "advanced",
                    "format": "markdown",
                },
            )
        if response.status_code != 200:
            return {}
        data = response.json()
        out: Dict[str, tuple] = {}
        for item in data.get("results", []) or []:
            url = (item.get("url") or "").strip()
            markdown = (item.get("raw_content") or "").strip()
            text = _markdown_to_prose(markdown)
            if url and len(text) > 400:
                out[url] = (text, markdown)
        return out
    except Exception:  # noqa: BLE001 - the extract is a fallback, never a dependency
        return {}
