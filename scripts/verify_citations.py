"""Check that every retained quote is verbatim on its cited page.

For each quote we refetch the cited URL and look for the text-fragment prefix in
the page's rendered prose. A quote that does not appear is a citation that would
not land, which is exactly what the brief says must not ship.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from oauth_investigator.extract import strip_markup  # noqa: E402
from oauth_investigator.fetch import Fetcher  # noqa: E402


def normalise(text: str) -> str:
    return " ".join(strip_markup(text).split()).lower()


def main(path: str) -> int:
    results = json.loads(Path(path).read_text())
    checked = matched = 0
    failures = []
    with Fetcher() as fetcher:
        cache = {}
        for result in results:
            guide = result.get("guide") or {}
            quotes = [r["quote"] for r in guide.get("requirements", [])] + [g["quote"] for g in guide.get("gates", [])]
            if result.get("non_oauth_quote"):
                quotes.append(result["non_oauth_quote"])
            for quote in quotes:
                checked += 1
                url = quote["url"]
                if url not in cache:
                    _, page = fetcher.fetch(url)
                    cache[url] = normalise(page.text) if page else ""
                haystack = cache[url]
                needle = normalise(quote["text"])
                prefix = " ".join(needle.split()[:10])
                ok = bool(haystack) and prefix in haystack
                if ok:
                    matched += 1
                else:
                    failures.append({"app": result["app"]["name"], "url": url, "quote": quote["text"][:120], "host_has_text": bool(haystack)})
    print(f"quotes checked: {checked}, prefix found on page: {matched}, failed: {len(failures)}")
    for failure in failures:
        print("  FAIL", failure["app"], "|", failure["quote"], "|", failure["url"])
    Path("artifacts/citation_check.json").write_text(json.dumps({"checked": checked, "matched": matched, "failures": failures}, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "artifacts/library.json"))
