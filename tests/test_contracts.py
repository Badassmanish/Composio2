"""Contract enforcement: shapes that must be impossible to build."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from oauth_investigator.contracts import (  # noqa: E402
    CONSOLE_STATUS,
    WAIT_NOT_STATED,
    AppIdentity,
    ComposioProbe,
    Difficulty,
    DocsRead,
    EvidenceQuote,
    FactGraph,
    InvestigationResult,
    Requirement,
    ReviewGate,
    ScoredGuide,
    TerminalOutcome,
    WaitClaim,
)
from oauth_investigator.rephrase import build_facts, render_summary, verify  # noqa: E402


def quote(kind="requirement", topic="privacy_policy", text="Your app must publish a privacy policy before launch."):
    return EvidenceQuote(text=text, url="https://docs.example.com/x", fragment_url="https://docs.example.com/x#:~:text=y", kind=kind, topic=topic)


def test_console_badge_is_the_only_value_allowed():
    assert CONSOLE_STATUS == "console-test-pending"
    probe = ComposioProbe(app_slug="x", slug_checked="x", url="u")
    result = InvestigationResult(
        app=AppIdentity(raw_input="x", input_kind="name", resolved=True),
        outcome=TerminalOutcome.S6_UNRESOLVED,
        base_state=TerminalOutcome.S6_UNRESOLVED,
        probe=probe,
        docs=DocsRead(attempts=[]),
        facts=FactGraph(),
    )
    assert result.console_status == "console-test-pending"
    with pytest.raises(ValidationError):
        InvestigationResult(
            app=AppIdentity(raw_input="x", input_kind="name"),
            outcome=TerminalOutcome.S6_UNRESOLVED,
            base_state=TerminalOutcome.S6_UNRESOLVED,
            probe=probe,
            docs=DocsRead(),
            facts=FactGraph(),
            console_status="tested-live",
        )


def test_a_stated_wait_needs_a_phrase_and_a_day_count():
    with pytest.raises(ValidationError):
        WaitClaim(status="stated", days=3)
    with pytest.raises(ValidationError):
        WaitClaim(status="not_stated", phrase="2-3 days")
    assert WaitClaim(status="not_stated").display == WAIT_NOT_STATED


def test_a_guide_with_a_gate_cannot_be_easy():
    gate = ReviewGate(id="g", name="App review", quote=quote("gate", "app_review"), wait=WaitClaim(status="not_stated"), trigger="t")
    with pytest.raises(ValidationError):
        ScoredGuide(difficulty=Difficulty(score=1, label="Easy", reasons=[]), gates=[gate])


def test_s8_requires_a_non_oauth_quote():
    probe = ComposioProbe(app_slug="x", slug_checked="x", url="u", auth_schemes=["API_KEY"], managed_oauth=False)
    with pytest.raises(ValidationError):
        InvestigationResult(
            app=AppIdentity(raw_input="x", input_kind="name", resolved=True),
            outcome=TerminalOutcome.S8_NO_OAUTH,
            base_state=TerminalOutcome.S8_NO_OAUTH,
            probe=probe,
            docs=DocsRead(),
            facts=FactGraph(),
        )


def test_unrated_states_must_list_attempts():
    probe = ComposioProbe(app_slug="x", slug_checked="x", url="u", managed_oauth=True)
    with pytest.raises(ValidationError):
        InvestigationResult(
            app=AppIdentity(raw_input="x", input_kind="name", resolved=True),
            outcome=TerminalOutcome.S2_MANAGED_BLOCKED,
            base_state=TerminalOutcome.S2_MANAGED_BLOCKED,
            probe=probe,
            docs=DocsRead(attempts=[]),
            facts=FactGraph(),
        )


def test_claim_verifier_rejects_a_hallucinated_wait():
    requirement = Requirement(id="req-1", name="Publish a privacy policy", topic="privacy_policy", quote=quote(), why_it_matters="w")
    facts = build_facts("Acme", True, [requirement], [], 2, "docs.acme.com")
    honest = render_summary(facts, "docs.acme.com", "Easy")
    assert verify(honest, facts).verified
    invented = honest.replace("wait not stated in docs", "wait 5-7 business days")
    checked = verify(invented, facts)
    assert not checked.verified and checked.reverted
    assert "5" in checked.rejected_tokens or "7" in checked.rejected_tokens
