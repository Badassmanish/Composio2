"""Batch and live CLI.

    python -m oauth_investigator.cli batch --out artifacts
    python -m oauth_investigator.cli live "Hugging Face" --out artifacts/live

Both call the same ``machine.investigate``. The batch run is just the live run
repeated over the seed list, which is the point: a library entry and a live answer
cannot drift apart because there is one engine.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Sequence

from .composio import ComposioCatalog
from .contracts import InvestigationResult
from .fetch import Fetcher, TTLCache
from .machine import Deps, investigate
from .render import render_artifact
from .research import build_corpus
from .synth import synthesize
from .seeds import names as seed_names

DEFAULT_OUT = Path("artifacts")


def make_deps() -> Deps:
    cache = TTLCache(ttl_seconds=900)
    fetcher = Fetcher(cache=cache)
    return Deps(fetcher=fetcher, catalog=ComposioCatalog(fetcher, cache=TTLCache(ttl_seconds=900)))


def run_one(raw: str, deps: Deps, deadline_s: float = 52.0, research: bool = False) -> InvestigationResult:
    result = investigate(raw, deps, deadline_s=deadline_s)
    if research:
        corpus = build_corpus(raw, result.docs.pages, tuple(result.app.allowed_roots), deps.fetcher)
        result.synthesis = synthesize(result, corpus)
    return result


def run_batch(apps: Sequence[str], deps: Deps, workers: int = 3, deadline_s: float = 52.0) -> List[InvestigationResult]:
    results: List[InvestigationResult] = []

    def task(slug: str) -> InvestigationResult:
        started = time.monotonic()
        result = investigate(slug, deps, deadline_s=deadline_s)
        print(
            f"  {slug:<12} {result.outcome.value:<3} {result.outcome_label:<34} "
            f"{len(result.docs.pages)}p/{len(result.docs.attempts)}u "
            f"{len(result.guide.requirements) if result.guide else 0}req "
            f"{int((time.monotonic() - started) * 1000)}ms",
            flush=True,
        )
        return result

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for result in pool.map(task, apps):
            results.append(result)
    return results


def dump_results(results: Sequence[InvestigationResult], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps([json.loads(r.model_dump_json()) for r in results], indent=2),
        encoding="utf-8",
    )


def build_artifact(
    results: Sequence[InvestigationResult],
    out: Path,
    cold_runs: Sequence[InvestigationResult] = (),
    title: str = "OAuth Integration Investigator & Library",
) -> Path:
    from .ledger import COMPONENTS, DEVIATIONS, LEDGER

    document = render_artifact(
        results,
        cold_runs=cold_runs,
        ledger=LEDGER,
        deviations=DEVIATIONS,
        components=COMPONENTS,
        title=title,
    )
    target = out / "library.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(document, encoding="utf-8")
    # Vercel serves static files from public/, so keep a copy there for the site.
    public_copy = Path("public/artifacts/library.html")
    if public_copy.parent.exists():
        public_copy.write_text(document, encoding="utf-8")
    return target


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="oauth-investigator")
    sub = parser.add_subparsers(dest="command", required=True)

    batch = sub.add_parser("batch", help="run the seed list and write the library artifact")
    batch.add_argument("--apps", default="", help="comma-separated slugs; default is the 29-app seed list")
    batch.add_argument("--out", default=str(DEFAULT_OUT))
    batch.add_argument("--workers", type=int, default=3)
    batch.add_argument("--deadline", type=float, default=52.0)

    live = sub.add_parser("live", help="investigate one app name or docs URL")
    live.add_argument("query")
    live.add_argument("--out", default=str(DEFAULT_OUT / "live"))
    live.add_argument("--deadline", type=float, default=52.0)
    live.add_argument("--research", action="store_true", help="search the web and synthesise guidance from the sources")

    args = parser.parse_args(argv)
    deps = make_deps()
    out = Path(args.out)
    try:
        if args.command == "batch":
            apps = [a.strip() for a in args.apps.split(",") if a.strip()] or seed_names()
            started = time.monotonic()
            print(f"batch: {len(apps)} apps", flush=True)
            results = run_batch(apps, deps, workers=args.workers, deadline_s=args.deadline)
            dump_results(results, out / "library.json")
            artifact = build_artifact(results, out)
            counts: Dict[str, int] = {}
            for result in results:
                counts[result.outcome.value] = counts.get(result.outcome.value, 0) + 1
            print(f"\nwrote {artifact} ({artifact.stat().st_size} bytes) in {int(time.monotonic() - started)}s")
            print("states:", ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
            return 0
        result = run_one(args.query, deps, deadline_s=args.deadline, research=args.research)
        slug = result.app.slug or "run"
        out.mkdir(parents=True, exist_ok=True)
        dump_results([result], out / f"{slug}.json")
        print(json.dumps({"outcome": result.outcome.value, "app": result.app.name, "ms": result.timing.total_ms}, indent=2))
        return 0
    finally:
        deps.fetcher.close()


if __name__ == "__main__":
    sys.exit(main())
