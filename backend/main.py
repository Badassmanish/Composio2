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

from backend import pipeline
from backend.catalog import catalog_summary, lookup_composio
from backend.schemas import (
    CollectRequest,
    InvestigateRequest,
    OAuthGuide,
    ProbeRequest,
    ResolveRequest,
    SynthesizeRequest,
)

load_dotenv()

VERIFIED_GUIDES_PATH = BASE_DIR / "backend" / "data" / "verified_guides.json"
FRONTEND_DIR = BASE_DIR / "frontend"

app = FastAPI(
    title="Composio OAuth Compass API",
    description="OAuth app setup and approval intelligence for agent builders",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _load_verified_guides() -> List[OAuthGuide]:
    if not VERIFIED_GUIDES_PATH.exists():
        return []
    raw = json.loads(VERIFIED_GUIDES_PATH.read_text(encoding="utf-8"))
    guides: List[OAuthGuide] = []
    for item in raw:
        try:
            guides.append(OAuthGuide.model_validate(item))
        except Exception:
            continue
    return guides


@app.get("/api/health")
async def health_check() -> Dict[str, Any]:
    guides = _load_verified_guides()
    summary = await catalog_summary()
    return {
        "status": "ok",
        "verified_count": len(guides),
        "live_llm_enabled": bool(os.environ.get("GEMINI_API_KEY", "").strip()),
        "search_key_enabled": bool(os.environ.get("TAVILY_API_KEY", "").strip()),
        "composio_toolkit_links": summary.get("toolkit_links"),
        "composio_index_checked_at": summary.get("checked_at"),
        "evidence_mode": "live probes + fetched docs",
    }


@app.get("/api/guides", response_model=List[OAuthGuide])
def get_guides(
    difficulty: Optional[str] = Query(default=None, description="Optional filter: Easy, Medium, or Hard"),
) -> List[OAuthGuide]:
    guides = _load_verified_guides()
    if difficulty:
        normalized = difficulty.strip().lower()
        guides = [g for g in guides if g.difficulty.lower() == normalized]
    return guides


@app.get("/api/guides/{guide_id}", response_model=OAuthGuide)
def get_guide(guide_id: str) -> OAuthGuide:
    for guide in _load_verified_guides():
        if guide.id == guide_id:
            return guide
    raise HTTPException(status_code=404, detail=f"No guide with id '{guide_id}'")


@app.get("/api/catalog/{slug}")
async def get_catalog_entry(slug: str) -> JSONResponse:
    """Live Composio managed-vs-BYO check for a toolkit slug."""
    entry = await lookup_composio(slug)
    return JSONResponse(status_code=200, content=entry)


@app.get("/api/catalog")
async def get_catalog_summary() -> Dict[str, Any]:
    return await catalog_summary()


@app.post("/api/investigate")
async def post_investigate(payload: InvestigateRequest) -> Dict[str, Any]:
    result = await pipeline.investigate_app(payload.query, payload.use_case)
    result["requested"] = payload.query.strip()
    return result


@app.post("/api/investigate/resolve")
async def post_resolve(payload: ResolveRequest) -> Dict[str, Any]:
    return await pipeline.stage_resolve(payload.query)


@app.post("/api/investigate/collect")
async def post_collect(payload: CollectRequest) -> Dict[str, Any]:
    return await pipeline.stage_collect(payload.app, payload.docs_urls)


@app.post("/api/investigate/probe")
async def post_probe(payload: ProbeRequest) -> Dict[str, Any]:
    pages = [{"url": url, "text": ""} for url in payload.docs_urls]
    # The client passes back page text for URL extraction; probes still run.
    return await pipeline.stage_probe(payload.app, pages, authorize_url=payload.authorize_url)


@app.post("/api/investigate/synthesize")
async def post_synthesize(payload: SynthesizeRequest) -> Dict[str, Any]:
    return await pipeline.stage_synthesize(
        payload.app, payload.use_case, payload.composio, payload.pages, payload.probes
    )


if FRONTEND_DIR.exists() and not os.environ.get("VERCEL"):
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
