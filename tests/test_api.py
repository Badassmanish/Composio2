"""Automated endpoint tests for Block 4 FastAPI backend."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.main import app
from backend.schemas import OAuthGuide

client = TestClient(app)


def test_health_endpoint() -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["verified_count"] == 6
    assert isinstance(body["live_llm_enabled"], bool)


def test_guides_endpoint_and_filter() -> None:
    resp = client.get("/api/guides")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 6
    for item in data:
        OAuthGuide.model_validate(item)

    hard_resp = client.get("/api/guides?difficulty=Hard")
    assert hard_resp.status_code == 200
    hard_data = hard_resp.json()
    assert len(hard_data) == 2
    assert {g["id"] for g in hard_data} == {"hubspot", "google-gmail"}


def test_catalog_endpoint() -> None:
    found = client.get("/api/catalog/github")
    assert found.status_code == 200
    assert found.json()["managed_oauth"] is True

    missing = client.get("/api/catalog/nonexistent-toolkit-xyz")
    assert missing.status_code == 404
    assert missing.json()["managed_oauth"] is None


def test_investigate_endpoint_valid_and_empty_query() -> None:
    resp = client.post("/api/investigate", json={"query": "Zendesk", "use_case": "b2b"})
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["trace"]) == 4
    assert body["mode"] in ("live", "fallback")
    guide = OAuthGuide.model_validate(body["guide"])
    assert guide.name == "Zendesk"

    empty_resp = client.post("/api/investigate", json={"query": "   ", "use_case": "b2b"})
    assert empty_resp.status_code == 422
