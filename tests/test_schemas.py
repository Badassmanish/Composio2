"""Unit tests for Block 1 Pydantic v2 contracts."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from backend.schemas import OAuthGuide


def _valid_guide_payload() -> dict:
    return {
        "id": "github",
        "name": "GitHub",
        "category": "Developer Tools",
        "difficulty": "Easy",
        "setup_time": "~10 mins",
        "setup_hours": 0.17,
        "approval_wait": "None (Instant)",
        "approval_days": 0,
        "managed_auth_status": "Composio Managed OAuth2 Available",
        "composio_decision": "Use Composio Managed Auth for rapid prototyping; BYO for branded B2B consent.",
        "gotcha_2026": "Starting Jan 5, 2027, newly registered apps on GitHub.com only support expiring user access tokens.",
        "agent_can_do": ["Extract required OAuth scopes", "Insert Composio callback URI"],
        "human_must_do": ["Log into GitHub Developer Settings with 2FA", "Copy Client Secret securely"],
        "steps": [
            "Open GitHub Settings -> Developer settings -> OAuth Apps",
            "Set Authorization callback URL to https://backend.composio.dev/api/v1/auth-apps/add",
        ],
        "verified_facts": [
            "OAuth Apps support instant creation without marketplace review.",
        ],
        "uncertainties": [],
        "tested_live": True,
        "sources": [
            {
                "title": "GitHub Creating an OAuth App",
                "url": "https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/creating-an-oauth-app",
            }
        ],
        "templates": [],
    }


def test_valid_guide_passes() -> None:
    guide = OAuthGuide.model_validate(_valid_guide_payload())
    assert guide.id == "github"
    assert guide.difficulty == "Easy"
    assert str(guide.sources[0].url).startswith("https://docs.github.com/")


def test_missing_source_url_fails() -> None:
    payload = _valid_guide_payload()
    payload["sources"] = [{"title": "Missing URL"}]
    with pytest.raises(ValidationError):
        OAuthGuide.model_validate(payload)


def test_invalid_difficulty_fails() -> None:
    payload = _valid_guide_payload()
    payload["difficulty"] = "Extreme"
    with pytest.raises(ValidationError):
        OAuthGuide.model_validate(payload)
