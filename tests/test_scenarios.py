"""One test per scenario, S1 to S10, offline and deterministic.

The pipeline is exercised through the same code path the live run uses; only the
network is replaced. Each test names the terminal state it is proving and asserts
the evidence that state requires, not just the label.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from oauth_investigator.composio import ComposioCatalog  # noqa: E402
from oauth_investigator.contracts import (  # noqa: E402
    WAIT_NOT_STATED,
    AttemptedURL,
    ComposioProbe,
    FetchedPage,
    TerminalOutcome,
)
from oauth_investigator.fetch import Fetcher  # noqa: E402
from oauth_investigator.machine import Deps, investigate  # noqa: E402

DOCS_HOST = "https://docs.github.com"


class FakeFetcher:
    """Serves a fixed map of URL -> (outcome, text) and records what was asked."""

    def __init__(self, pages: Dict[str, Tuple[str, str]], browser_reason: str = "browser tier unavailable in tests") -> None:
        self.pages = pages
        self.asked: List[str] = []
        self.browser_reason = browser_reason

    def _lookup(self, url: str) -> Tuple[str, str]:
        if url in self.pages:
            return self.pages[url]
        for prefix, value in self.pages.items():
            if prefix.endswith("*") and url.startswith(prefix[:-1]):
                return value
        return ("not_found", "")

    def fetch(self, url: str, provider_domains=(), extra_domains=(), allow_markdown_variant=True):
        self.asked.append(url)
        outcome, text = self._lookup(url)
        if outcome != "ok":
            return AttemptedURL(url=url, status_code=403 if outcome == "blocked" else 404, outcome=outcome), None
        page = FetchedPage(
            url=url,
            title="Docs",
            text=text,
            prose_chars=len(text),
            tier="http",
            is_docs_host=True,
        )
        return AttemptedURL(url=url, status_code=200, outcome="ok", prose_chars=len(text)), page

    def get_text(self, url: str, accept: str = "text/plain"):
        self.asked.append(url)
        outcome, text = self._lookup(url)
        if outcome != "ok":
            return AttemptedURL(url=url, status_code=404, outcome=outcome, tier="discovery"), ""
        return AttemptedURL(url=url, status_code=200, outcome="ok", tier="discovery"), text

    def close(self) -> None:
        return None


class FakeCatalog:
    def __init__(self, managed: Optional[bool], schemes: Sequence[str] = ("OAUTH2",)) -> None:
        self.managed = managed
        self.schemes = list(schemes)

    def probe(self, app_slug: str, slug_checked: str) -> ComposioProbe:
        return ComposioProbe(
            app_slug=app_slug,
            slug_checked=slug_checked,
            url=f"https://docs.composio.dev/toolkits/{slug_checked}.md",
            http_status=200,
            managed_oauth=self.managed,
            auth_schemes=self.schemes,
            note="fake catalog",
        )


PLAIN_DOCS = (
    "GitHub OAuth apps let you delegate access to your account. "
    "You register the application in developer settings and users authorise it. "
    "The integration can then act on the user's behalf within the scopes granted. "
    "Nothing on this page describes an additional review step for the provider. "
    "This paragraph exists only so the page has enough prose to count as readable documentation. "
    + " ".join(
        [
            "The page explains how a developer registers a client and receives credentials.",
            "It describes the authorisation request and the callback that follows it.",
            "It lists the scopes an integration may ask for and what each one allows.",
            "It explains how a user can revoke access from their account settings later.",
            "It documents rate limits that apply to every call made by the integration.",
            "It points to the changelog so a developer can follow changes to the API.",
            "It describes how to rotate credentials without breaking live installations.",
            "It explains the difference between an organisation owned app and a personal one.",
            "It notes that the same rules apply to every account regardless of plan.",
            "It ends with a support link for developers who get stuck during setup.",
        ]
    )
)

GATE_WITH_WAIT = (
    PLAIN_DOCS
    + " Every app that needs production access must complete a manual review process that usually takes 2-3 business days."
)

GATE_WITHOUT_WAIT = (
    PLAIN_DOCS
    + " Your app must pass the provider's app review process before you can distribute it to other accounts."
)

NON_OAUTH_DOCS = (
    "Authentication uses a personal access token that you generate in your account settings. "
    "There is no delegated authorisation flow for this API. "
    "You send the token in the request header on every call you make to the service. "
    + PLAIN_DOCS
)


def run(query: str, pages: Dict[str, Tuple[str, str]], managed: Optional[bool], schemes: Sequence[str] = ("OAUTH2",)):
    fetcher = FakeFetcher(pages)
    deps = Deps(fetcher=fetcher, catalog=FakeCatalog(managed, schemes))  # type: ignore[arg-type]
    return investigate(query, deps)


# --------------------------------------------------------------------- S1..S10

def test_s1_managed_and_readable_is_a_scored_guide():
    result = run("github", {DOCS_HOST + "*": ("ok", PLAIN_DOCS)}, managed=True)
    assert result.outcome is TerminalOutcome.S1_MANAGED_READABLE
    assert result.guide is not None and result.docs.readable
    assert result.probe.managed_oauth is True
    assert result.console_status == "console-test-pending"


def test_s2_managed_but_blocked_is_unrated_with_every_url():
    result = run("github", {DOCS_HOST + "*": ("blocked", "")}, managed=True)
    assert result.outcome is TerminalOutcome.S2_MANAGED_BLOCKED
    assert result.guide is None
    assert result.docs.attempts, "S2 must list every attempted URL"
    assert all(attempt.url for attempt in result.docs.attempts)
    assert any(attempt.outcome in ("blocked", "js_shell", "login_wall", "cloudflare") for attempt in result.docs.attempts)


def test_s3_byo_and_readable_is_a_register_your_own_guide():
    result = run("github", {DOCS_HOST + "*": ("ok", PLAIN_DOCS)}, managed=False)
    assert result.outcome is TerminalOutcome.S3_BYO_READABLE
    assert result.guide is not None
    assert result.probe.managed_oauth is False


def test_s4_byo_but_blocked_is_unrated():
    result = run("github", {DOCS_HOST + "*": ("blocked", "")}, managed=False)
    assert result.outcome is TerminalOutcome.S4_BYO_BLOCKED
    assert result.guide is None
    assert result.docs.attempts


def test_s5_no_public_docs_is_unrated_and_invents_nothing():
    result = run("github", {DOCS_HOST + "*": ("not_found", "")}, managed=True)
    assert result.outcome is TerminalOutcome.S5_NO_DOCS
    assert result.guide is None
    assert result.docs.block_reason == "no_docs_surface"


def test_s6_unresolved_input_is_echoed_back():
    result = run("qzxwv-not-an-app", {"*": ("not_found", "")}, managed=None)
    assert result.outcome is TerminalOutcome.S6_UNRESOLVED
    assert result.app.raw_input == "qzxwv-not-an-app"
    assert "nearest brand" in " ".join(result.uncertainties).lower()


def test_s7_pasted_docs_url_is_normalised_then_routed():
    url = DOCS_HOST + "/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app"
    result = run(url, {url: ("ok", PLAIN_DOCS), DOCS_HOST + "*": ("ok", PLAIN_DOCS)}, managed=True)
    assert result.app.normalized_from == "S7"
    assert result.app.canonical_domain == "github.com"
    assert result.outcome in {
        TerminalOutcome.S1_MANAGED_READABLE,
        TerminalOutcome.S3_BYO_READABLE,
        TerminalOutcome.S9_GATE_WAIT,
        TerminalOutcome.S10_GATE_NO_WAIT,
    }


def test_s8_non_oauth_app_is_out_of_scope_with_a_quote():
    result = run("github", {DOCS_HOST + "*": ("ok", NON_OAUTH_DOCS)}, managed=False, schemes=("API_KEY",))
    assert result.outcome is TerminalOutcome.S8_NO_OAUTH
    assert result.non_oauth_quote is not None
    assert "personal access token" in result.non_oauth_quote.text.lower()
    assert result.guide is None


def test_s9_gate_with_stated_wait_carries_the_exact_figure():
    result = run("github", {DOCS_HOST + "*": ("ok", GATE_WITH_WAIT)}, managed=True)
    assert result.outcome is TerminalOutcome.S9_GATE_WAIT
    assert result.guide is not None
    gate = result.guide.gates[0]
    assert gate.wait.status == "stated"
    assert "2-3 business days" in gate.wait.phrase
    assert gate.wait.days == 3
    assert "#:~:text=" in gate.quote.fragment_url


def test_s10_gate_without_wait_uses_the_literal_string():
    result = run("github", {DOCS_HOST + "*": ("ok", GATE_WITHOUT_WAIT)}, managed=True)
    assert result.outcome is TerminalOutcome.S10_GATE_NO_WAIT
    gate = result.guide.gates[0]
    assert gate.wait.status == "not_stated"
    assert gate.wait.display == "wait not stated in docs"
    assert WAIT_NOT_STATED == "wait not stated in docs"


class ExplodingFetcher(FakeFetcher):
    """Every fetch raises the way a sandbox does when a name will not resolve."""

    def __init__(self, error: Exception) -> None:
        super().__init__({})
        self.error = error

    def fetch(self, url, provider_domains=(), extra_domains=(), allow_markdown_variant=True):
        raise self.error

    def get_text(self, url, accept="text/plain"):
        raise self.error


def test_a_resolution_failure_lands_in_a_state_not_a_crash():
    deps = Deps(fetcher=ExplodingFetcher(OSError(16, "Device or resource busy")), catalog=FakeCatalog(True))  # type: ignore[arg-type]
    result = investigate("SAP", deps)
    assert result.outcome in {TerminalOutcome.S6_UNRESOLVED, TerminalOutcome.S2_MANAGED_BLOCKED, TerminalOutcome.S4_BYO_BLOCKED, TerminalOutcome.S5_NO_DOCS}
    assert result.uncertainties


def test_an_engine_exception_on_a_known_app_is_unrated_with_attempts():
    deps = Deps(fetcher=ExplodingFetcher(RuntimeError("boom")), catalog=FakeCatalog(True))  # type: ignore[arg-type]
    result = investigate("github", deps)
    assert result.outcome is TerminalOutcome.S2_MANAGED_BLOCKED
    assert result.docs.attempts, "an Unrated state must still list what was attempted"
    assert any("RuntimeError" in item for item in result.uncertainties)
