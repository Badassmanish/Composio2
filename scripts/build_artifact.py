"""Build the single-file artifact from the batch library plus the cold live runs."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from oauth_investigator.contracts import InvestigationResult  # noqa: E402
from oauth_investigator.cli import build_artifact  # noqa: E402

COLD = ["supabase", "plaid", "webflow", "deel", "mailchimp", "huggingface"]


def load(path: Path) -> InvestigationResult:
    return InvestigationResult.model_validate(json.loads(path.read_text())[0])


def main() -> int:
    out = Path("artifacts")
    library = [InvestigationResult.model_validate(row) for row in json.loads((out / "library.json").read_text())]
    cold = [load(out / "live" / f"{slug}.json") for slug in COLD if (out / "live" / f"{slug}.json").exists()]
    target = build_artifact(library, out, cold_runs=cold)
    print(f"wrote {target} ({target.stat().st_size} bytes) with {len(library)} guides and {len(cold)} cold runs")
    print("cold states:", [(r.app.name, r.outcome.value, r.timing.total_ms) for r in cold])
    return 0


if __name__ == "__main__":
    sys.exit(main())
