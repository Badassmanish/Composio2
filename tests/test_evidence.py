"""Tests for the evidence-first library and the extraction rules."""

from __future__ import annotations

import json
from pathlib import Path

from backend.extract import find_quotes, find_wait, score_difficulty
from backend.schemas import OAuthGuide

GUIDES_PATH = Path(__file__).resolve().parent.parent / "backend" / "data" / "verified_guides.json"
REDIRECT_URI = "https://backend.composio.dev/api/v1/auth-apps/add"


def load_guides() -> list[OAuthGuide]:
    raw = json.loads(GUIDES_PATH.read_text(encoding="utf-8"))
    return [OAuthGuide.model_validate(item) for item in raw]


def test_library_validates_and_is_not_empty() -> None:
    guides = load_guides()
    assert len(guides) >= 20, "the library should cover a meaningful set of apps"
    ids = [g.id for g in guides]
    assert len(ids) == len(set(ids)), "guide ids must be unique"


def test_every_guide_carries_evidence() -> None:
    for guide in load_guides():
        assert guide.sources, f"{guide.id} must cite at least one source"
        assert guide.evidence, f"{guide.id} must carry evidence rows"
        assert guide.uncertainties, f"{guide.id} must state what it could not verify"
        assert guide.scored is True, "only scored guides belong in the library"
        assert guide.tested_live is False, "no guide may claim a live console registration"
        # The Composio redirect URI is the one value every BYO guide depends on.
        blob = " ".join(guide.steps) + " " + " ".join(b.fix for b in guide.blockers)
        assert REDIRECT_URI in blob, f"{guide.id} should name the Composio redirect URI"


def test_requirements_and_gates_are_quoted() -> None:
    quoted = 0
    for guide in load_guides():
        for requirement in guide.requirements:
            if requirement.quote:
                quoted += 1
                assert requirement.source_url, f"{guide.id}: a quote must name its source"
        for gate in guide.gates:
            if gate.quote:
                assert gate.source_url, f"{guide.id}: a gate quote must name its source"
    assert quoted >= 5, "the library should quote provider docs wherever it states a requirement"


def test_probe_evidence_is_recorded_with_timestamps() -> None:
    probed = [g for g in load_guides() if g.probes]
    assert len(probed) >= 20, "most guides should carry live probe results"
    for guide in probed:
        for probe in guide.probes:
            assert probe.checked_at, "a probe without a timestamp is not evidence"
            assert probe.outcome, "a probe must say what it observed"


def test_difficulty_is_explained() -> None:
    for guide in load_guides():
        assert 1 <= guide.difficulty_score <= 5
        assert guide.difficulty in {"Easy", "Medium", "Hard", "Unrated"}
        assert guide.difficulty_reasons, f"{guide.id} must say why it scored {guide.difficulty_score}"


def test_find_wait_ignores_token_lifetimes() -> None:
    text = (
        "Access tokens expire and refresh tokens are valid for 12 months. "
        "Most apps are reviewed within 10 business days of submission. "
    )
    days, phrase, quote = find_wait(text)
    assert days == 10, f"expected the review wait, got {days} from {phrase!r}"
    assert "10 business days" in (phrase or "")


def test_find_wait_converts_weeks() -> None:
    days, _phrase, _quote = find_wait("Apps distributed publicly go through review, which can take up to 10 weeks.")
    assert days == 70


def test_find_quotes_prefers_instructions_over_code() -> None:
    text = (
        "// Required, call the setRedirectUri function to specify a valid redirect URI for the app. "
        "You must register the redirect URI exactly as it will be sent, including the trailing slash. "
    )
    quotes = find_quotes(text, r"redirect\s*(?:uri|url)", require=("redirect",), max_quotes=1)
    assert quotes and quotes[0].startswith("You must register"), quotes


def test_score_difficulty_rewards_gates_and_audits() -> None:
    score, label, reasons = score_difficulty(
        requirements=[{"name": f"req {i}"} for i in range(8)],
        gates=[{"name": "Provider review"}],
        by_topic={"security_review": [{"quote": "a CASA audit is required", "url": "https://example.com"}]},
        max_wait_days=70,
        probes=[{"status": 400, "url": "https://example.com/oauth/authorize"}],
    )
    assert score == 5 and label == "Hard"
    assert len(reasons) >= 4
