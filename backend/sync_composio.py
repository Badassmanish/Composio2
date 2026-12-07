"""Sync Composio toolkit Managed vs. BYO OAuth2 metadata into backend/data/composio_catalog.json."""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, List
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

CATALOG_PATH = Path(__file__).resolve().parent / "data" / "composio_catalog.json"
COMPOSIO_TOOLKITS_URL = "https://backend.composio.dev/api/v3/toolkits?limit=1000"

# Baseline reference counts documented in Composio's Managed Auth catalog (Dec 2026)
REFERENCE_TOTALS = {"total": 687, "managed": 139, "byo": 548}

FALLBACK_TOOLKITS: List[Dict[str, Any]] = [
    {"slug": "github", "name": "GitHub", "managed_oauth": True, "schemes": ["OAUTH2"]},
    {"slug": "linear", "name": "Linear", "managed_oauth": True, "schemes": ["OAUTH2"]},
    {"slug": "notion", "name": "Notion", "managed_oauth": True, "schemes": ["OAUTH2"]},
    {"slug": "slack", "name": "Slack", "managed_oauth": True, "schemes": ["OAUTH2"]},
    {"slug": "hubspot", "name": "HubSpot", "managed_oauth": True, "schemes": ["OAUTH2"]},
    {"slug": "google", "name": "Google", "managed_oauth": True, "schemes": ["OAUTH2"]},
    {"slug": "gmail", "name": "Gmail", "managed_oauth": True, "schemes": ["OAUTH2"]},
    {"slug": "figma", "name": "Figma", "managed_oauth": True, "schemes": ["OAUTH2"]},
    {"slug": "salesforce", "name": "Salesforce", "managed_oauth": True, "schemes": ["OAUTH2"]},
    {"slug": "jira", "name": "Jira", "managed_oauth": True, "schemes": ["OAUTH2"]},
    {"slug": "discord", "name": "Discord", "managed_oauth": False, "schemes": []},
    {"slug": "airtable", "name": "Airtable", "managed_oauth": True, "schemes": ["OAUTH2"]},
]


def _fetch_live_toolkits(api_key: str) -> Dict[str, Dict[str, Any]]:
    """Fetch toolkits from Composio API v3 using COMPOSIO_API_KEY."""
    request = Request(
        COMPOSIO_TOOLKITS_URL,
        headers={
            "x-api-key": api_key,
            "Accept": "application/json",
            "User-Agent": "composio-oauth-compass/1.0",
        },
        method="GET",
    )
    with urlopen(request, timeout=15) as response:
        payload = json.loads(response.read().decode("utf-8"))

    items = payload.get("items", payload) if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        raise ValueError("Unexpected response structure from Composio toolkits endpoint")

    toolkits: Dict[str, Dict[str, Any]] = {}
    for item in items:
        slug = str(item.get("slug") or item.get("key") or "").strip().lower()
        if not slug:
            continue
        name = str(item.get("name") or slug.title()).strip()
        raw_schemes = item.get("composio_managed_auth_schemes") or []
        schemes = [str(s).upper() for s in raw_schemes]
        managed_oauth = "OAUTH2" in schemes
        toolkits[slug] = {
            "slug": slug,
            "name": name,
            "managed_oauth": managed_oauth,
            "schemes": schemes,
        }
    return toolkits


def _build_fallback_toolkits() -> Dict[str, Dict[str, Any]]:
    """Return baseline offline catalog seeded for core providers."""
    return {entry["slug"]: dict(entry) for entry in FALLBACK_TOOLKITS}


def sync_catalog(force_fallback: bool = False, output_path: Path = CATALOG_PATH) -> Dict[str, Any]:
    """Sync Composio toolkit metadata and persist compact lookup JSON."""
    api_key = os.environ.get("COMPOSIO_API_KEY", "").strip()
    source = "fallback"
    toolkits: Dict[str, Dict[str, Any]]

    if not force_fallback and api_key:
        try:
            toolkits = _fetch_live_toolkits(api_key)
            source = "composio_api"
            logger.info("Fetched live Composio toolkit catalog (%d entries).", len(toolkits))
        except (HTTPError, URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
            logger.warning("Live Composio sync failed (%s); falling back to offline seed.", type(exc).__name__)
            toolkits = _build_fallback_toolkits()
    else:
        if not force_fallback and not api_key:
            logger.info("COMPOSIO_API_KEY not set; using offline fallback catalog.")
        else:
            logger.info("Running in explicit --fallback mode.")
        toolkits = _build_fallback_toolkits()

    managed_count = sum(1 for tk in toolkits.values() if tk["managed_oauth"])
    byo_count = len(toolkits) - managed_count

    catalog = {
        "source": source,
        "summary": {
            "total_toolkits": len(toolkits),
            "managed_oauth_count": managed_count,
            "byo_oauth_count": byo_count,
            "reference_totals": REFERENCE_TOTALS,
        },
        "toolkits": toolkits,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")

    logger.info(
        "Catalog written to %s | Managed OAuth2: %d | BYO OAuth: %d | Total indexed: %d "
        "(Composio platform baseline: %d managed / %d BYO across %d toolkits)",
        output_path,
        managed_count,
        byo_count,
        len(toolkits),
        REFERENCE_TOTALS["managed"],
        REFERENCE_TOTALS["byo"],
        REFERENCE_TOTALS["total"],
    )
    return catalog


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync Composio OAuth toolkit catalog.")
    parser.add_argument(
        "--fallback",
        action="store_true",
        help="Seed offline baseline catalog without calling Composio API.",
    )
    args = parser.parse_args()
    sync_catalog(force_fallback=args.fallback)


if __name__ == "__main__":
    main()
