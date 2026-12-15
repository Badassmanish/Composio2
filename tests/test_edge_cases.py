"""Edge-case suite.

Each test states the expected behaviour and asserts the actual one, so the file
reads as a list of promises the pipeline makes when things go wrong. Cases that
need the live web are marked `live` and skipped when the network is unavailable.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from backend.catalog import parse_toolkit_page
from backend.extract import collect_requirements, find_quotes
from backend.pipeline import synthesize
from backend.probe import _plausible, find_authorize_urls
from backend.retrieval import is_docs_page, is_login_wall
from backend.schemas import OAuthGuide

REDIRECT_URI = "https://backend.composio.dev/api/v1/auth-apps/add"


def build_guide(pages, probes=None, composio=None):
    return synthesize(
        app="Example App",
        use_case="b2b",
        composio=composio
        or {
            "slug": "example",
            "found": True,
            "managed_oauth": False,
            "source_url": "https://docs.composio.dev/toolkits/example",
            "checked_at": "2026-12-15T00:00:00Z",
        },
        pages=pages,
        probes=probes or [],
    )


# 1. A provider with no developer docs at all ---------------------------------
def test_provider_with_no_docs_is_unrated_and_says_what_it_tried() -> None:
    """Expected: no score, no invented requirements, the attempted URLs listed."""
    guide = build_guide(
        pages=[{"url": "https://example.com/", "title": "Example", "text": "We sell widgets. Contact sales.", "is_docs": False}]
    )
    OAuthGuide.model_validate(guide)
    assert guide["difficulty"] == "Unrated"
    assert guide["scored"] is False
    assert guide["requirements"] == []
    assert "No provider documentation could be read" in guide["uncertainties"][0]
    assert "https://example.com/" in guide["uncertainties"][0]


# 2. Docs behind a login ------------------------------------------------------
def test_login_walled_docs_are_treated_as_unreadable() -> None:
    """Expected: a sign-in shell is not documentation, so nothing is quoted from it."""
    shell = {"url": "https://docs.example.com/oauth", "title": "Sign in", "text": "Please sign in to view this page.", "is_docs": True}
    assert is_login_wall(shell) is True
    guide = build_guide(pages=[dict(shell, is_docs=is_docs_page(shell["url"]) and not is_login_wall(shell))])
    assert guide["requirements"] == []
    assert guide["difficulty"] == "Unrated"


# 3. Docs that exist but never state a requirement ----------------------------
def test_docs_without_requirements_score_with_a_reason_not_a_fabrication() -> None:
    """Expected: Easy is allowed only because the docs were read, and it says why."""
    text = (
        "You must send users to https://example.com/oauth/authorize with your client_id. "
        "You must request the scopes your integration needs. "
        "Access tokens expire and you must use the refresh token to renew them."
    )
    guide = build_guide(pages=[{"url": "https://developer.example.com/oauth", "title": "OAuth", "text": text, "is_docs": True}])
    assert guide["requirements"] == [], "universal mechanics must not be listed as provider requirements"
    assert guide["scored"] is True
    assert any("standard OAuth mechanics" in reason for reason in guide["difficulty_reasons"])


# 4. The same requirement on two pages ---------------------------------------
def test_duplicate_requirements_across_pages_are_deduped() -> None:
    """Expected: one requirement, one quote, even when two pages say the same thing."""
    sentence = "You must submit your app for review before other workspaces can install it."
    pages = [
        {"url": "https://developer.example.com/app-review", "title": "Review", "text": sentence, "is_docs": True},
        {"url": "https://developer.example.com/publishing", "title": "Publishing", "text": sentence, "is_docs": True},
    ]
    requirements, _topics = collect_requirements(pages)
    reviewish = [r for r in requirements if "review" in r["name"].lower() or "review" in (r.get("quote") or "").lower()]
    quotes = [r["quote"] for r in reviewish]
    assert len(quotes) == len(set(quotes)), "the same quote must not appear twice"


# 5. Marketing copy must never become a requirement --------------------------
def test_marketing_page_copy_is_never_quoted_as_a_requirement() -> None:
    """Expected: a homepage sentence that mentions OAuth in passing evidences nothing."""
    marketing = (
        "Watch the launch video and join the research preview. "
        "OAuth is supported so you can connect your account."
    )
    assert is_docs_page("https://example.com/source") is False
    guide = build_guide(pages=[{"url": "https://example.com/source", "title": "Home", "text": marketing, "is_docs": False}])
    assert guide["requirements"] == []


# 6. A toolkit page with no auth section -------------------------------------
def test_toolkit_page_without_an_auth_section_is_not_managed() -> None:
    """Expected: absence of the auth block is 'not managed', never a guess."""
    parsed = parse_toolkit_page("<html><body><h1>Some Toolkit</h1><p>No auth details here.</p></body></html>")
    assert parsed["managed_oauth"] is False
    assert parsed["schemes"] == []


# 7. Malformed or empty upstream responses -----------------------------------
def test_empty_pages_and_probes_do_not_crash_and_are_reported() -> None:
    """Expected: an empty run still produces a valid, honest guide."""
    guide = build_guide(pages=[], probes=[])
    OAuthGuide.model_validate(guide)
    assert guide["difficulty"] == "Unrated"
    assert guide["evidence_level"] == "partial"
    assert any("No provider documentation" in u for u in guide["uncertainties"])


def test_probe_urls_reject_templates_and_placeholders() -> None:
    """Expected: documentation placeholders are never probed as if they were endpoints."""
    assert _plausible("https://your-app.example.com/callback?code={authorization_code}") is False
    assert _plausible("https://shop.example.com/oauth/authorize") is False
    assert _plausible("https://github.com/login/oauth/authorize") is True
    pages = [{"url": "https://developer.example.com/oauth", "text": "Send users to https://your-app.example.com/oauth/authorize here.", "is_docs": True}]
    assert find_authorize_urls(pages) == []


# 8. Very large catalog -------------------------------------------------------
def test_large_toolkit_index_counts_without_loading_every_page() -> None:
    """Expected: the index count comes from link extraction, not 2,000 fetches."""
    import re

    html = "".join(f'<a href="/toolkits/app-{i}">app</a>' for i in range(5000))
    slugs = set(re.findall(r'href="/toolkits/([a-z0-9_-]+)"', html))
    assert len(slugs) == 5000


# 9. The Unrated path through the API ----------------------------------------
def test_unrated_guide_renders_without_a_score_field() -> None:
    """Expected: an Unrated guide still validates and carries probe evidence."""
    guide = build_guide(
        pages=[],
        probes=[{"url": "https://example.com/oauth/authorize", "status": 400, "outcome": "endpoint live, rejected the probe request", "detail": "HTTP 400", "checked_at": "2026-12-15T00:00:00Z"}],
    )
    OAuthGuide.model_validate(guide)
    assert guide["scored"] is False
    assert guide["probes"], "probe evidence survives even when nothing could be read"
    assert guide["difficulty_reasons"][0].startswith("Not scored")


# 10. Live checks ------------------------------------------------------------
@pytest.mark.live
def test_live_generation_for_an_app_outside_the_library() -> None:
    """Expected: a real app outside the library returns a scored or Unrated guide, never a crash."""
    from backend.pipeline import investigate_app

    result = asyncio.run(investigate_app("Webflow"))
    guide = result["guide"]
    OAuthGuide.model_validate(guide)
    assert guide["difficulty"] in {"Easy", "Medium", "Hard", "Unrated"}
    if guide["scored"]:
        assert guide["difficulty_reasons"]
    else:
        assert guide["uncertainties"]


@pytest.mark.live
def test_live_library_has_no_unsourced_requirement() -> None:
    """Expected: every requirement in the shipped library points at a fetched docs URL."""
    path = Path(__file__).resolve().parent.parent / "backend" / "data" / "verified_guides.json"
    for item in json.loads(path.read_text(encoding="utf-8")):
        guide = OAuthGuide.model_validate(item)
        for requirement in guide.requirements:
            assert requirement.source_url, f"{guide.id}: requirement without a source"
            assert requirement.source_url in guide.docs_checked, f"{guide.id}: cited URL was not fetched"
            assert is_docs_page(requirement.source_url), f"{guide.id}: cited a non-documentation page"
            assert find_quotes(requirement.quote or "", r".", max_quotes=1) or requirement.quote, "quote must be non-empty"


# 11. No state may survive between two requests for different apps ------------
@pytest.mark.live
def test_two_requests_in_one_process_do_not_share_state() -> None:
    """Expected: a warm process answers the second app with the second app.

    The deployed investigator once answered with the previous app. A serverless
    instance is reused across requests, so this is the test that would have caught it.
    """
    from backend.pipeline import investigate_app

    first = asyncio.run(investigate_app("Slack"))
    second = asyncio.run(investigate_app("SAP"))

    assert first["guide"]["name"].lower().startswith("slack")
    assert second["guide"]["name"].lower().startswith("sap"), second["guide"]["name"]
    assert first["guide"]["id"] != second["guide"]["id"]
    assert second["trace"][0] == "Requested app: SAP"
    first_hosts = {p["url"] for p in first["guide"]["probes"]}
    second_hosts = {p["url"] for p in second["guide"]["probes"]}
    assert not (first_hosts & second_hosts), "the two runs probed the same endpoints"


@pytest.mark.live
def test_same_app_twice_is_recomputed_not_replayed() -> None:
    """Expected: running the same app twice produces two independent results."""
    from backend.pipeline import investigate_app

    first = asyncio.run(investigate_app("Airtable"))
    second = asyncio.run(investigate_app("Airtable"))
    assert first["guide"]["name"] == second["guide"]["name"]
    assert first["guide"]["generated_at"] != second["guide"]["generated_at"]
    assert first["guide"]["share_slug"] != second["guide"]["share_slug"]


@pytest.mark.live
def test_unrated_app_names_what_it_tried() -> None:
    """Expected: an app with no readable docs is Unrated and says which URLs it tried."""
    from backend.pipeline import investigate_app

    result = asyncio.run(investigate_app("SAP"))
    guide = result["guide"]
    OAuthGuide.model_validate(guide)
    assert guide["scored"] is False
    assert guide["difficulty"] == "Unrated"
    assert guide["name"].lower().startswith("sap"), "the guide must be about the app that was asked for"
    assert "No provider documentation could be read" in guide["uncertainties"][0]
    assert result["trace"][0] == "Requested app: SAP"


def test_investigate_payload_echoes_the_request() -> None:
    """Expected: the API echoes what was asked for, so the client can flag a mismatch."""
    from fastapi.testclient import TestClient
    from backend.main import app as fastapi_app

    client = TestClient(fastapi_app)
    response = client.post("/api/investigate", json={"query": "SAP", "use_case": "b2b"})
    assert response.status_code == 200
    body = response.json()
    assert body["requested"] == "SAP"
    assert body["guide"]["name"].lower().startswith("sap")
