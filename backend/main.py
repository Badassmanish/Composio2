"""FastAPI backend for Composio OAuth Compass."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.agent_researcher import investigate_app
from backend.schemas import InvestigateRequest, OAuthGuide

load_dotenv()

VERIFIED_GUIDES_PATH = BASE_DIR / "backend" / "data" / "verified_guides.json"
CATALOG_PATH = BASE_DIR / "backend" / "data" / "composio_catalog.json"
FRONTEND_DIR = BASE_DIR / "frontend"

app = FastAPI(
    title="Composio OAuth Compass API",
    description="Developer OAuth Setup & Approval Intelligence Platform",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _load_verified_guides() -> List[OAuthGuide]:
    try:
        raw = json.loads(VERIFIED_GUIDES_PATH.read_text(encoding="utf-8"))
        return [OAuthGuide.model_validate(item) for item in raw]
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Verified guides data invalid: {type(exc).__name__}")


@app.get("/api/health")
def health_check() -> Dict[str, Any]:
    """Return service health, verified guide count, and live LLM availability."""
    verified_count = 0
    try:
        verified_count = len(_load_verified_guides())
    except HTTPException:
        verified_count = 0

    live_llm_enabled = bool(
        os.environ.get("GEMINI_API_KEY", "").strip() or os.environ.get("OPENAI_API_KEY", "").strip()
    )
    return {
        "status": "ok",
        "verified_count": verified_count,
        "live_llm_enabled": live_llm_enabled,
    }


@app.get("/api/guides", response_model=List[OAuthGuide])
def get_guides(
    difficulty: Optional[str] = Query(default=None, description="Optional filter: Easy, Medium, or Hard"),
) -> List[OAuthGuide]:
    """Return all verified OAuth guides, optionally filtered by difficulty."""
    guides = _load_verified_guides()
    if difficulty:
        normalized = difficulty.strip().lower()
        guides = [g for g in guides if g.difficulty.lower() == normalized]
    return guides


@app.get("/api/catalog/{slug}")
def get_catalog_entry(slug: str) -> JSONResponse:
    """Return Managed vs. BYO OAuth status for a toolkit slug."""
    normalized = slug.strip().lower()
    if not CATALOG_PATH.exists():
        return JSONResponse(status_code=404, content={"slug": normalized, "managed_oauth": None, "schemes": []})
    try:
        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise HTTPException(status_code=500, detail="Catalog JSON corrupt")

    toolkits = catalog.get("toolkits", {})
    entry = toolkits.get(normalized)
    if not entry:
        return JSONResponse(status_code=404, content={"slug": normalized, "managed_oauth": None, "schemes": []})

    return JSONResponse(
        status_code=200,
        content={
            "slug": entry.get("slug", normalized),
            "managed_oauth": bool(entry.get("managed_oauth")),
            "schemes": list(entry.get("schemes") or []),
        },
    )


@app.post("/api/investigate")
async def post_investigate(payload: InvestigateRequest) -> Dict[str, Any]:
    """Run live or fallback OAuth investigation for an app name or docs URL."""
    return await investigate_app(payload.query, payload.use_case)


if FRONTEND_DIR.exists() and not os.environ.get("VERCEL"):
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
