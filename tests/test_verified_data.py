"""Validation tests for Block 3 verified provider guides."""

from __future__ import annotations

import json
from pathlib import Path

from backend.schemas import OAuthGuide

VERIFIED_GUIDES_PATH = Path(__file__).resolve().parent.parent / "backend" / "data" / "verified_guides.json"
REQUIRED_REDIRECT_URI = "https://backend.composio.dev/api/v1/auth-apps/add"


def test_all_six_verified_guides_validate() -> None:
    raw = json.loads(VERIFIED_GUIDES_PATH.read_text(encoding="utf-8"))
    assert isinstance(raw, list)
    assert len(raw) == 6

    guides = [OAuthGuide.model_validate(item) for item in raw]
    ids = {g.id for g in guides}
    assert ids == {"github", "linear", "notion", "slack", "hubspot", "google-gmail"}

    for guide in guides:
        combined_text = " ".join(guide.steps + guide.verified_facts + [t.content for t in guide.templates])
        assert REQUIRED_REDIRECT_URI in combined_text, f"{guide.id} missing required Composio redirect URI"
        assert len(guide.sources) >= 1, f"{guide.id} must cite at least one official doc URL"

    slack = next(g for g in guides if g.id == "slack")
    assert any(t.format == "yaml" for t in slack.templates)

    google = next(g for g in guides if g.id == "google-gmail")
    assert len(google.templates) >= 1
