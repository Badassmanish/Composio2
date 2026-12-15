"""Hardening tests for the paths that only show up in production.

Each test here stands for something that broke, or nearly broke, against the live
deployment: the extract fallback, the synthesis retry, the verifier's floor, the
no-key path, cache scoping, and the four states the page can render.

No test here touches the network. The fallbacks are exercised with a fake
transport or a monkeypatched function, so a red test means the code path is
wrong, not that a provider was slow.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from oauth_investigator import research, resolve, synth  # noqa: E402
from oauth_investigator.contracts import (  # noqa: E402
    AppIdentity,
    AttemptedURL,
    Finding,
    FetchedPage,
    InvestigationResult,
)
from oauth_investigator.research import Corpus, Source  # noqa: E402
from oauth_investigator.fetch import Fetcher, TTLCache  # noqa: E402


# --- 1. The extract fallback ------------------------------------------------


def _identity() -> AppIdentity:
    return AppIdentity(
        raw_input="Example",
        input_kind="name",
        name="Example",
        slug="example",
        canonical_domain="example.com",
        docs_hosts=["example.com"],
        allowed_roots=["example.com"],
        resolved=True,
    )


def _fake_fetcher(outcome: str, status: int | None):
    """A fetcher that always fails the way a docs portal fails."""

    class Fake:
        cache = None
        browser_reason = "no browser in this deployment"

        def fetch(self, url, **_kwargs):
            return (
                AttemptedURL(url=url, outcome=outcome, status_code=status, tier="http"),
                None,
            )

        def get_text(self, url, **_kwargs):
            return AttemptedURL(url=url, outcome="not_found", tier="http"), ""

    return Fake()


def test_a_js_shell_docs_page_is_read_through_the_extract(monkeypatch):
    monkeypatch.setattr(
        resolve,
        "tavily_extract",
        lambda urls, timeout=8.0: {urls[0]: ("A long page of prose. " * 60, "## Heading\n- item")},
    )
    docs = resolve.discover(
        _identity(),
        _fake_fetcher("js_shell", 200),
        seeds=["https://example.com/docs/oauth"],
        budget_seconds=5,
    )
    assert docs.readable is True
    assert docs.pages and docs.pages[0].tier == "discovery"
    assert docs.pages[0].is_docs_host is True
    assert any(a.tier == "discovery" and a.outcome == "ok" for a in docs.attempts)


def test_a_404_docs_page_is_read_through_the_extract(monkeypatch):
    monkeypatch.setattr(
        resolve,
        "tavily_extract",
        lambda urls, timeout=8.0: {urls[0]: ("Another long page of prose. " * 60, "## Heading\n- item")},
    )
    docs = resolve.discover(
        _identity(),
        _fake_fetcher("not_found", 404),
        seeds=["https://example.com/docs/oauth"],
        budget_seconds=5,
    )
    assert docs.readable is True
    assert docs.pages[0].tier == "discovery"


def test_when_the_extract_also_fails_the_state_stays_honest(monkeypatch):
    monkeypatch.setattr(resolve, "tavily_extract", lambda urls, timeout=8.0: {})
    monkeypatch.setattr(resolve, "search", lambda *a, **k: ([], "tavily", "Tavily returned HTTP 403."))
    docs = resolve.discover(
        _identity(),
        _fake_fetcher("js_shell", 200),
        seeds=["https://example.com/docs/oauth"],
        budget_seconds=5,
    )
    assert docs.readable is False
    assert docs.pages == []
    assert docs.block_reason == "js_shell"


# --- 2. Steps from the page's structure ------------------------------------


def test_steps_come_from_headings_and_lists_not_from_obligations():
    from oauth_investigator.steps import extract_steps

    page = FetchedPage(
        url="https://example.com/docs/oauth",
        title="OAuth",
        prose_chars=500,
        raw=(
            "<h2>Create an OAuth app</h2><ul><li>Open the developer dashboard</li>"
            "<li>Click Create app</li></ul><pre><code>client_id</code></pre>"
            "<h2>Overview</h2><ul><li>Nothing to do here</li></ul>"
        ),
    )
    steps = extract_steps([page])
    assert [step.heading for step in steps] == ["Create an OAuth app"]
    assert steps[0].items == ["Open the developer dashboard", "Click Create app"]
    assert steps[0].code == "client_id"
    assert steps[0].url == "https://example.com/docs/oauth"


def test_markdown_from_the_extract_keeps_its_structure():
    from oauth_investigator.steps import extract_steps, markdown_to_html

    markdown = "## Register the integration\n- Paste the redirect URI\n- Click Register\n"
    page = FetchedPage(
        url="https://example.com/docs",
        title="Docs",
        prose_chars=200,
        raw=markdown_to_html(markdown),
    )
    steps = extract_steps([page])
    assert steps and steps[0].heading == "Register the integration"


# --- 3. Synthesis: retry on timeout, and the deterministic floor ------------


def _result() -> InvestigationResult:
    from oauth_investigator.contracts import (
        Difficulty,
        DocsRead,
        FactGraph,
        Requirement,
        ScoredGuide,
        EvidenceQuote,
    )
    from oauth_investigator.contracts import ComposioProbe

    quote = EvidenceQuote(
        text="Your app must publish a privacy policy before the consent screen can go live.",
        url="https://example.com/docs",
        fragment_url="https://example.com/docs#:~:text=privacy",
    )
    guide = ScoredGuide(
        difficulty=Difficulty(score=2, label="Medium", reasons=["one requirement"]),
        requirements=[
            Requirement(id="req-1", name="Publish a privacy policy", topic="privacy_policy", quote=quote, why_it_matters="The consent screen needs one.")
        ],
    )
    return InvestigationResult(
        app=_identity(),
        outcome="S3",
        base_state="S3",
        probe=ComposioProbe(app_slug="example", slug_checked="example", url="https://composio.dev/tools/example", managed_oauth=False),
        docs=DocsRead(pages=[FetchedPage(url="https://example.com/docs", prose_chars=900, is_docs_host=True)], readable=True),
        guide=guide,
        facts=FactGraph(numbers=[], entities=["Example"], requirement_count=1, gate_count=0, wait_display="wait not stated in docs", managed_label="Register your own OAuth app", app_name="Example"),
    )


def _corpus() -> Corpus:
    corpus = Corpus(query="Example", searched=True, search_provider="tavily", search_note="Tavily returned 1 result.")
    corpus.sources.append(
        Source(url="https://example.com/docs", title="Docs", text="Your app must publish a privacy policy before the consent screen can go live.", kind="provider-docs", is_provider=True)
    )
    return corpus


def test_a_timeout_on_one_model_falls_through_to_the_next(monkeypatch):
    calls = {"n": 0}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": json.dumps({"sections": [], "unestablished": []})}]}}]}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, *a, **k):
            calls["n"] += 1
            if calls["n"] == 1:
                raise httpx.ReadTimeout("forced timeout")
            return FakeResponse()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(synth.httpx, "Client", FakeClient)
    result = synth.synthesize(_result(), _corpus())
    assert calls["n"] >= 2, "the first model timed out and the code did not try another"
    assert result.available is True


def test_when_every_model_fails_the_sections_still_render(monkeypatch):
    class AlwaysTimeout:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, *a, **k):
            raise httpx.ReadTimeout("forced timeout")

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(synth.httpx, "Client", AlwaysTimeout)
    result = synth.synthesize(_result(), _corpus())
    assert result.available is False
    names = [section.name for section in result.sections]
    assert "gotchas" in names, "the privacy policy requirement should render without the model"
    assert "deterministic extractor" in result.note


# --- 4. The verifier's floor ------------------------------------------------


def test_a_claim_whose_source_is_not_in_the_corpus_is_rejected():
    finding = Finding(text="You must publish a privacy policy.", source_url="https://elsewhere.example/page")
    assert synth.verify_finding(finding, _corpus(), set()) == "source_not_in_corpus"


def test_a_quote_that_is_not_in_the_source_is_rejected():
    finding = Finding(
        text="You must publish a privacy policy.",
        source_url="https://example.com/docs",
        quote="This sentence is not on the page.",
    )
    assert synth.verify_finding(finding, _corpus(), set()) == "quote_not_in_source"


def test_a_supported_claim_passes():
    finding = Finding(
        text="You must publish a privacy policy.",
        source_url="https://example.com/docs",
        quote="Your app must publish a privacy policy before the consent screen can go live.",
    )
    assert synth.verify_finding(finding, _corpus(), set()) is None


# --- 5. No search provider --------------------------------------------------


def test_without_a_key_the_search_step_says_so_and_invents_nothing(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    results, provider, note = research.search("anything")
    assert results == []
    assert provider == "none"
    assert "No search provider is configured" in note


def test_the_corpus_keeps_only_what_was_actually_read(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    corpus = research.build_corpus("Example", [FetchedPage(url="https://example.com/docs", title="Docs", prose_chars=900, text="Body text.")], ["example.com"], fetcher=None)
    assert [source.url for source in corpus.sources] == ["https://example.com/docs"]
    assert corpus.searched is False


# --- 6. Cache scoping -------------------------------------------------------


def test_two_investigations_do_not_share_a_cache():
    first = TTLCache(ttl_seconds=900)
    second = TTLCache(ttl_seconds=900)
    first.set("https://example.com/toolkit", {"managed": True})
    assert first.get("https://example.com/toolkit") is not None
    assert second.get("https://example.com/toolkit") is None


def test_each_fetcher_gets_its_own_cache():
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text="ok"))
    first, second = Fetcher(transport=transport), Fetcher(transport=transport)
    first.cache.set("https://example.com/toolkit", {"managed": True})
    assert second.cache.get("https://example.com/toolkit") is None


# --- 7. The four states the page renders ------------------------------------


def test_the_deployed_page_carries_all_four_states():
    page = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
    for marker in (
        "Nothing investigated yet",
        "Researching now",
        "The investigation did not finish",
        "What you must configure",
    ):
        assert marker in page, f"the built page is missing the {marker!r} state"


# --- 8. Domain resolution: the company with docs wins -----------------------


class _DomainFetcher:
    """A fetcher that knows exactly which domains answer and which serve docs."""

    def __init__(self, pages: dict[str, int], docs_hosts: set[str]):
        self.pages = pages          # url -> prose chars, only these answer
        self.docs_hosts = docs_hosts
        self.cache = None
        self.browser_reason = "no browser in this deployment"

    def fetch(self, url, **_kwargs):
        from oauth_investigator.contracts import AttemptedURL, FetchedPage

        if url in self.pages:
            chars = self.pages[url]
            host = url.split("//")[1].split("/")[0]
            return (
                AttemptedURL(url=url, status_code=200, outcome="ok", tier="http"),
                FetchedPage(url=url, title=host, prose_chars=chars, text="OAuth API developer docs " * 20, is_docs_host=host in self.docs_hosts),
            )
        return AttemptedURL(url=url, status_code=404, outcome="not_found", tier="http"), None


def _resolve_with(fetcher, name):
    identity, _seeds, _attempts = resolve.resolve(name, fetcher)
    return identity


def test_tally_resolves_to_the_domain_with_docs_not_the_first_that_answers():
    fetcher = _DomainFetcher(
        pages={
            "https://tally.com": 900,
            "https://tally.so": 900,
            "https://tally.ai": 900,
            "https://developers.tally.so": 800,
        },
        docs_hosts={"developers.tally.so"},
    )
    assert _resolve_with(fetcher, "Tally").canonical_domain == "tally.so"


def test_cloudflare_resolves_to_the_domain_with_docs_not_cloudflare_ai():
    fetcher = _DomainFetcher(
        pages={
            "https://cloudflare.com": 900,
            "https://cloudflare.ai": 900,
            "https://developers.cloudflare.com": 800,
        },
        docs_hosts={"developers.cloudflare.com"},
    )
    assert _resolve_with(fetcher, "Cloudflare").canonical_domain == "cloudflare.com"


def test_a_name_only_a_marketing_site_owns_still_resolves():
    fetcher = _DomainFetcher(pages={"https://acme.com": 900}, docs_hosts=set())
    assert _resolve_with(fetcher, "Acme").canonical_domain == "acme.com"


def test_a_candidate_that_redirects_to_another_host_does_not_win():
    """cloudflare.ai redirects to cloudflare.com/solutions/ai: same company, wrong label."""
    from oauth_investigator.contracts import AttemptedURL, FetchedPage

    class Redirecting(_DomainFetcher):
        def fetch(self, url, **kwargs):
            if url == "https://cloudflare.ai":
                return (
                    AttemptedURL(url=url, status_code=200, outcome="ok", tier="http"),
                    FetchedPage(url="https://www.cloudflare.com/solutions/ai/", title="Cloudflare AI", prose_chars=900, text="OAuth API developer docs " * 20),
                )
            return super().fetch(url, **kwargs)

    fetcher = Redirecting(
        pages={
            "https://cloudflare.com": 900,
            "https://developers.cloudflare.com": 800,
            "https://developers.cloudflare.ai": 800,
        },
        docs_hosts={"developers.cloudflare.com", "developers.cloudflare.ai"},
    )
    assert _resolve_with(fetcher, "Cloudflare").canonical_domain == "cloudflare.com"
