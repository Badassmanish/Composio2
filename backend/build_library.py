"""Build the guide library by running the real pipeline over a list of apps.

Usage:
    python -m backend.build_library            # all apps in the list
    python -m backend.build_library zendesk figma pipedrive
    python -m backend.build_library --merge    # keep existing guides, add/refresh these

Every guide this writes was produced by fetching that provider's docs, reading
Composio's toolkit page, and probing the provider's OAuth endpoints at build time.
Nothing is typed by hand, so a guide cannot claim more than the pipeline found.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from backend.pipeline import investigate_app  # noqa: E402
from backend.schemas import OAuthGuide  # noqa: E402

OUT_PATH = BASE_DIR / "backend" / "data" / "verified_guides.json"

# Spread deliberately across the difficulty range: instant dev-mode apps,
# review-gated apps, and apps that need verification or an audit.
LIBRARY_APPS: List[str] = [
    "github", "linear", "notion", "figma", "trello", "calendly",
    "discord", "airtable", "asana", "dropbox", "box", "zendesk",
    "slack", "hubspot", "jira", "zoom", "intercom", "pipedrive",
    "monday", "shopify", "stripe", "salesforce", "google", "linkedin",
    "x", "docusign", "facebook", "microsoft",
    "freshdesk", "twilio", "datadog", "gusto", "servicenow", "canvas",
]


async def build(apps: List[str], merge: bool) -> None:
    existing: Dict[str, Any] = {}
    if merge and OUT_PATH.exists():
        for item in json.loads(OUT_PATH.read_text(encoding="utf-8")):
            existing[item["id"]] = item

    results: Dict[str, Any] = dict(existing)
    for index, app in enumerate(apps, start=1):
        try:
            outcome = await investigate_app(app)
            guide = OAuthGuide.model_validate(outcome["guide"])
        except Exception as exc:  # noqa: BLE001
            print(f"[{index}/{len(apps)}] {app}: FAILED ({type(exc).__name__}: {exc})")
            continue
        payload = guide.model_dump(mode="json")
        results[payload["id"]] = payload
        print(
            f"[{index}/{len(apps)}] {payload['name']:<22} {payload['difficulty']:<6} "
            f"score={payload['difficulty_score']} reqs={len(payload['requirements'])} "
            f"gates={len(payload['gates'])} probes={len(payload['probes'])} "
            f"level={payload['evidence_level']} wait={payload['approval_days']}d"
        )

    ordered = sorted(results.values(), key=lambda g: (g["difficulty_score"], g["name"]))
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(ordered, indent=2), encoding="utf-8")
    print(f"\nWrote {len(ordered)} guides to {OUT_PATH}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("apps", nargs="*", help="App names or docs URLs (default: the library list)")
    parser.add_argument("--merge", action="store_true", help="Merge into the existing file instead of replacing it")
    args = parser.parse_args()
    apps = args.apps or LIBRARY_APPS
    asyncio.run(build(apps, args.merge))


if __name__ == "__main__":
    main()
