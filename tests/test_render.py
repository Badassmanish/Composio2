"""The single-file output: self-contained, phone-first, and impossible to ship
without the console-test-pending badge."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from oauth_investigator.contracts import (  # noqa: E402
    AppIdentity,
    ComposioProbe,
    Difficulty,
    DocsRead,
    EvidenceQuote,
    FactGraph,
    FetchedPage,
    InvestigationResult,
    Requirement,
    ReviewGate,
    ScoredGuide,
    Summary,
    TerminalOutcome,
    TraceStep,
    WaitClaim,
)
from oauth_investigator.render import CSS, render_artifact  # noqa: E402


def _result(name="Acme", gate_wait=None) -> InvestigationResult:
    quote = EvidenceQuote(
        text="Your app must publish a privacy policy before the consent screen goes live.",
        url="https://docs.acme.com/oauth",
        fragment_url="https://docs.acme.com/oauth#:~:text=Your%20app%20must%20publish",
        page_title="Acme OAuth",
        kind="requirement",
        topic="privacy_policy",
    )
    requirement = Requirement(id="req-1", name="Publish a privacy policy", topic="privacy_policy", quote=quote, why_it_matters="Reviewers check it.")
    gates = []
    if gate_wait is not None:
        gate_quote = EvidenceQuote(
            text="Your app must pass the app review process before distribution.",
            url="https://docs.acme.com/review",
            fragment_url="https://docs.acme.com/review#:~:text=Your%20app%20must%20pass",
            kind="gate",
            topic="app_review",
        )
        gates.append(
            ReviewGate(
                id="gate-review",
                name="Provider app review",
                quote=gate_quote,
                wait=WaitClaim(status=gate_wait[0], phrase=gate_wait[1], days=gate_wait[2]),
                trigger="Distribution beyond test users",
            )
        )
    return InvestigationResult(
        app=AppIdentity(raw_input=name, input_kind="name", name=name, slug=name.lower(), canonical_domain="acme.com", allowed_roots=["acme.com"], resolved=True),
        outcome=TerminalOutcome.S9_GATE_WAIT if gates else TerminalOutcome.S1_MANAGED_READABLE,
        base_state=TerminalOutcome.S1_MANAGED_READABLE,
        probe=ComposioProbe(app_slug="acme", slug_checked="acme", url="https://docs.composio.dev/toolkits/acme.md", http_status=200, managed_oauth=True, auth_schemes=["OAUTH2"]),
        docs=DocsRead(
            pages=[FetchedPage(url="https://docs.acme.com/oauth", title="Acme OAuth", text="x" * 900, prose_chars=900, is_docs_host=True)],
            attempts=[],
            readable=True,
        ),
        guide=ScoredGuide(
            difficulty=Difficulty(score=3, label="Medium", reasons=["A provider review gate exists."]),
            requirements=[requirement],
            gates=gates,
            agent_can_do=["Read the docs."],
            human_must_do=["Create the app."],
            setup_estimate="~25 mins",
        ),
        facts=FactGraph(numbers=["1"], entities=["Acme"], requirement_count=1, gate_count=len(gates)),
        summary=Summary(text="Acme: Composio manages this app's OAuth credentials.", verified=True),
        trace=[TraceStep(stage="resolve", detail="resolved", elapsed_ms=3)],
    )


def test_output_is_one_self_contained_file():
    html = render_artifact([_result()])
    assert html.startswith("<!doctype html>")
    assert "<style>" in html and "</style>" in html
    assert "<script>" in html and "</script>" in html
    # no asset-loading references to the network
    assert not re.search(r"<script[^>]+src=", html, re.I)
    assert not re.search(r"<link[^>]+href=", html, re.I)
    assert not re.search(r"<img[^>]+src=", html, re.I)
    assert "@import" not in html


def test_every_guide_carries_the_console_badge():
    html = render_artifact([_result("Acme"), _result("Beta")])
    assert html.count("console-test-pending") >= 2


def test_badge_cannot_be_omitted():
    # The template raises if a card loses the badge; this asserts the guard exists.
    from oauth_investigator import render

    source = Path(render.__file__).read_text()
    assert 'raise AssertionError("every guide card must carry the console-test-pending badge")' in source


def test_mobile_rules_are_present():
    assert "viewport" in render_artifact([_result()])
    assert "min-height:44px" in CSS.replace(" ", "")
    assert "font:16px" in CSS
    assert "overflow-x:hidden" in CSS.replace(" ", "")
    assert "375" in CSS or "max-width:420px" in CSS


def test_trace_is_collapsible_and_citations_are_links():
    html = render_artifact([_result()])
    assert "<details><summary>Audit trace" in html
    assert '#:~:text=' in html
    assert 'target="_blank"' in html


def test_wait_string_renders_verbatim():
    html = render_artifact([_result(gate_wait=("not_stated", None, None))])
    assert "wait not stated in docs" in html
