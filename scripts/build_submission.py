"""Build the submission PDF from the repository's own documents.

    python scripts/build_submission.py --out /downloads/submission.pdf
    python scripts/build_submission.py --out /tmp/x.pdf \
        --shot /downloads/slack.png:"Slack - run on build 3bcafa5" \
        --shot /downloads/sap.png:"SAP - run on build 3bcafa5"

Every section is read from the files that ship in the repo, so the PDF cannot drift
from the code or from the data. The library table is generated from
backend/data/verified_guides.json. Screenshots are optional and each carries the
caption it is given, so a run is attributed to the build it came from.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUIDES = ROOT / "backend" / "data" / "verified_guides.json"

CSS = """
body { font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; font-size: 11pt; line-height: 1.5; color: #0f172a; }
h1 { font-size: 20pt; border-bottom: 2px solid #4f46e5; padding-bottom: 4px; page-break-before: always; }
h1:first-of-type { page-break-before: avoid; }
h2 { font-size: 14pt; margin-top: 18px; color: #1e293b; }
h3 { font-size: 12pt; color: #334155; }
code, pre { font-family: "DejaVu Sans Mono", monospace; font-size: 9pt; background: #f1f5f9; }
pre { padding: 8px; border-left: 3px solid #cbd5e1; white-space: pre-wrap; }
table { border-collapse: collapse; width: 100%; font-size: 8.5pt; margin: 10px 0; }
th, td { border: 1px solid #e2e8f0; padding: 4px 6px; text-align: left; vertical-align: top; }
th { background: #f8fafc; }
blockquote { border-left: 3px solid #a5b4fc; margin-left: 0; padding-left: 10px; color: #475569; }
a { color: #4338ca; }
figure { margin: 14px 0; page-break-inside: avoid; }
figure img { width: 100%; max-width: 100%; border: 1px solid #cbd5e1; }
figcaption { font-size: 9pt; color: #475569; margin-top: 4px; }
"""


def library_table() -> str:
    guides = json.loads(GUIDES.read_text(encoding="utf-8"))
    rows = [
        "| App | Difficulty | Score | Setup (est.) | Approval wait | Evidence | Reqs | Probes |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for guide in sorted(guides, key=lambda g: (g["difficulty_score"], g["name"])):
        rows.append(
            f"| {guide['name']} | {guide['difficulty']} | {guide['difficulty_score']}/5 | {guide['setup_time']} | "
            f"{guide['approval_wait']} | {guide['evidence_level']} | {len(guide['requirements'])} | {len(guide['probes'])} |"
        )
    return "\n".join(rows)


def body_without_title(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return text.split("\n", 1)[1] if text.startswith("#") else text


def build(out: Path, shots: list[tuple[Path, str]]) -> None:
    guides = json.loads(GUIDES.read_text(encoding="utf-8"))
    count = len(guides)
    probed = sum(1 for g in guides if g["evidence_level"] == "probed")

    head = f"""---
title: "Composio OAuth Compass"
subtitle: "OAuth app setup and approval intelligence for agent builders"
author: "Manish Bhol"
date: "15 December 2026"
---

**Live app:** https://composio2.vercel.app

**Source:** https://github.com/Badassmanish/Composio2

## What this is

A working tool that answers the four questions a developer has before their users can connect an app to their agent:

1. Do I need to register an OAuth app at all, or does Composio already provide one?
2. How much work is this, and is there a review wait I should plan a launch around?
3. What will the provider actually require, and what will get me rejected?
4. What can an agent do for me, and where do I have to take over?

The brief sets a library of 100 apps as the target. This ships {count} as the prototype scope the brief allows, and the live path covers any app beyond them on demand, including ones nobody picked in advance. {probed} of the {count} carry a live HTTP probe; every factual claim carries either that probe or a quoted sentence from the provider's own documentation.

Two things are deliberately not claimed: no OAuth app was registered to produce these guides, and no review was submitted. Every guide says so on its face.

\\newpage

## The library

Each row was produced by the pipeline in this repository: it fetched that provider's documentation, read Composio's toolkit page for the app, and probed the provider's authorize endpoint. Nothing in this table was typed by hand.

{library_table()}

\\newpage
"""

    live_section = ""
    if shots:
        parts = [
            "# Part 1 - Live runs on apps the builder did not pick\n",
            "Three apps that are not in the library, run through the deployed investigator. "
            "Each image shows the trace and the result card for that run, and each caption names the build it came from.\n",
        ]
        for path, caption in shots:
            parts.append(f'<figure><img src="{path}" alt="{caption}"><figcaption>{caption}</figcaption></figure>\n')
        live_section = "\n".join(parts) + "\n\\newpage\n\n"

    doc = (
        head
        + live_section
        + "# Part 2 - What was built, and the decisions behind it\n\n"
        + body_without_title(ROOT / "README.md")
        + "\n\n\\newpage\n\n"
        + "# Part 3 - Using the tool\n\n"
        + body_without_title(ROOT / "docs" / "USER_GUIDE.md")
        + "\n\n\\newpage\n\n"
        + "# Part 4 - What was verified, and what was corrected\n\n"
        + body_without_title(ROOT / "docs" / "VERIFICATION_LOG.md")
        + "\n\n\\newpage\n\n"
        + "# Part 5 - Test results\n\n"
        + body_without_title(ROOT / "docs" / "TEST_RESULTS.md")
        + "\n"
    )

    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        md = tmpdir / "submission.md"
        css = tmpdir / "style.css"
        html = tmpdir / "submission.html"
        md.write_text(doc, encoding="utf-8")
        css.write_text(CSS, encoding="utf-8")
        subprocess.run(
            ["pandoc", str(md), "-o", str(html), "--standalone", "--css", str(css),
             "--metadata", "title=Composio OAuth Compass"],
            check=True,
        )
        subprocess.run(
            ["wkhtmltopdf", "--enable-local-file-access", "--footer-center", "[page] / [topage]",
             "--footer-font-size", "8", "--margin-top", "16mm", "--margin-bottom", "14mm",
             str(html), str(out)],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    print(f"wrote {out} ({out.stat().st_size} bytes)")


def parse_shot(value: str) -> tuple[Path, str]:
    path, _, caption = value.partition(":")
    return Path(path).expanduser(), caption or Path(path).name


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, help="destination PDF path")
    parser.add_argument("--shot", action="append", default=[], help="PATH:CAPTION, repeatable")
    args = parser.parse_args()
    for tool in ("pandoc", "wkhtmltopdf"):
        if shutil.which(tool) is None:
            sys.exit(f"{tool} is required")
    build(Path(args.out), [parse_shot(s) for s in args.shot])


if __name__ == "__main__":
    main()
