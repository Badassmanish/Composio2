"""Endpoint tests for the FastAPI surface."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.catalog import parse_toolkit_page
from backend.main import app
from backend.schemas import OAuthGuide

client = TestClient(app)
GUIDES_PATH = Path(__file__).resolve().parent.parent / "backend" / "data" / "verified_guides.json"


def library_size() -> int:
    return len(json.loads(GUIDES_PATH.read_text(encoding="utf-8")))


def test_health_endpoint() -> None:
    """Health reports the real library size and whether keys are present."""
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["verified_count"] == library_size()
    assert isinstance(body["live_llm_enabled"], bool)
    assert body["evidence_mode"] == "live probes + fetched docs"


def test_guides_endpoint_and_filter() -> None:
    """Every shipped guide validates against the contract, and difficulty filters work."""
    response = client.get("/api/guides")
    assert response.status_code == 200
    guides = response.json()
    assert len(guides) == library_size()
    for item in guides:
        OAuthGuide.model_validate(item)

    for difficulty in ("Easy", "Medium", "Hard"):
        filtered = client.get(f"/api/guides?difficulty={difficulty}").json()
        assert all(g["difficulty"] == difficulty for g in filtered)


def test_single_guide_endpoint() -> None:
    """One guide can be fetched by id, and an unknown id is a 404."""
    first = client.get("/api/guides").json()[0]
    response = client.get(f"/api/guides/{first['id']}")
    assert response.status_code == 200
    assert response.json()["id"] == first["id"]
    assert client.get("/api/guides/does-not-exist").status_code == 404


def test_toolkit_page_parser_reads_managed_auth() -> None:
    """A Composio toolkit page is parsed for managed auth and schemes."""
    html = """
    <html><body><h2>Authentication Details
      <a href="/toolkits/managed-auth">Composio-managed OAuth available</a></h2>
      <div>OAuth2</div><div>API_KEY</div>
      <p>Use your own GitHub OAuth App when you want users to see your app's name.</p>
    </body></html>
    """
    parsed = parse_toolkit_page(html)
    assert parsed["managed_oauth"] is True
    assert "OAUTH2" in parsed["schemes"]
    assert parsed["byo_note"] and "your own" in parsed["byo_note"]


def test_synthesize_requires_no_keys(monkeypatch) -> None:
    """The whole point: a guide can be produced with no LLM and no search key."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    from backend.pipeline import synthesize

    guide = synthesize(
        app="Example",
        use_case="b2b",
        composio={"slug": "example", "found": True, "managed_oauth": False, "source_url": "https://docs.composio.dev/toolkits/example"},
        pages=[
            {
                "url": "https://developer.example.com/oauth",
                "title": "Example OAuth",
                "text": (
                    "You must register the redirect URI exactly as it will be sent. "
                    "Apps that request sensitive scopes require verification of the app, which can take up to 6 weeks. "
                    "You must add each account as a test user; the app stays limited to test users until review passes."
                ),
            }
        ],
        probes=[{"url": "https://example.com/oauth/authorize", "status": 400, "outcome": "endpoint live, rejected the probe request", "detail": "HTTP 400", "checked_at": "2026-12-15T00:00:00Z"}],
    )
    OAuthGuide.model_validate(guide)
    assert guide["requirements"], "requirements should be extracted from the fetched text"
    assert guide["gates"] and guide["gates"][0]["wait"], "the review wait should be quoted"
    assert guide["approval_days"] == 42
    assert guide["evidence_level"] == "probed"
    assert guide["tested_live"] is False
    assert any("not a measurement" in u for u in guide["uncertainties"])
