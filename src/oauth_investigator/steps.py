"""Steps read from a docs page's own structure.

Provider docs do not phrase setup as obligations. They phrase it as a heading
that names the task, a list of things to click, and a code block with the value
to paste. The sentence-based firewall in `extract.py` is right to refuse those as
"obligations", but dropping them leaves a reader with nothing to do.

This module reads the structure instead: each heading opens a step, the list
items and code blocks under it are its actions, and a nearby sentence becomes the
supporting quote when one exists. When no sentence qualifies, the step still
renders and cites the heading and the page URL, which is a weaker claim and is
labelled as one.
"""

from __future__ import annotations

import html as _html
import re
from typing import List, Optional, Sequence

from .contracts import FetchedPage, Step

_HEADING = re.compile(r"<h([23])[^>]*>(.*?)</h\1>", re.IGNORECASE | re.DOTALL)
_LIST_ITEM = re.compile(r"<li[^>]*>(.*?)</li>", re.IGNORECASE | re.DOTALL)
_CODE = re.compile(r"<code[^>]*>(.*?)</code>", re.IGNORECASE | re.DOTALL)
_TAGS = re.compile(r"<[^>]+>")

# A heading that is navigation, not a task.
_NOT_A_TASK = re.compile(
    r"^(overview|introduction|contents|table of contents|related|see also|further reading|"
    r"next steps?|resources|references|faq|changelog|support|contact|legal|privacy|terms)\b",
    re.IGNORECASE,
)
_TASK_VERB = re.compile(
    r"\b(create|register|configure|set ?up|add|enable|install|generate|copy|paste|redirect|"
    r"authori[sz]e|connect|install|choose|select|enter|fill|submit|publish|upload|invite|"
    r"request|grant|assign|verify|test|install)\b",
    re.IGNORECASE,
)


def _text(fragment: str) -> str:
    return " ".join(_html.unescape(_TAGS.sub(" ", fragment)).split())


def extract_steps(pages: Sequence[FetchedPage], limit: int = 12) -> List[Step]:
    """One Step per task heading, from the page's raw HTML."""
    steps: List[Step] = []
    for page in pages:
        raw = getattr(page, "raw", "") or ""
        if not raw or "<h" not in raw.lower():
            continue
        for match in _HEADING.finditer(raw):
            heading = _text(match.group(2))
            if len(heading) < 6 or len(heading) > 140 or _NOT_A_TASK.match(heading):
                continue
            tail = raw[match.end() : match.end() + 4000]
            stop = _HEADING.search(tail)
            block = tail[: stop.start()] if stop else tail
            items = [_text(item) for item in _LIST_ITEM.findall(block)]
            items = [item for item in items if 8 < len(item) < 240][:5]
            codes = [_text(code) for code in _CODE.findall(block)]
            codes = [code for code in codes if 2 < len(code) < 120][:2]
            if not items and not codes:
                continue
            if not _TASK_VERB.search(heading) and not items:
                continue
            steps.append(
                Step(
                    heading=heading,
                    items=items,
                    code=codes[0] if codes else None,
                    url=page.url,
                )
            )
            if len(steps) >= limit:
                return steps
    return steps


def steps_as_text(step: Step) -> str:
    parts = [step.heading.rstrip(":.") + "."]
    if step.items:
        parts.append(" ".join(item.rstrip(".") + "." for item in step.items))
    if step.code:
        parts.append(f"Value to use: {step.code}.")
    return " ".join(parts)


_MD_HEAD = re.compile(r"^(#{1,4})\s+(.*)$")
_MD_ITEM = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+(.*)$")


def markdown_to_html(markdown: str) -> str:
    """Give extracted markdown enough structure for the step reader.

    Tavily returns markdown, not HTML, so a page read that way has no headings for
    `extract_steps`. This converts headings, list items and fenced code into the
    tags the step reader looks for, without pretending to be a full renderer.
    """
    out: List[str] = []
    in_code = False
    for raw in markdown.splitlines():
        line = raw.rstrip()
        if line.strip().startswith("```"):
            in_code = not in_code
            out.append("<pre><code>" if in_code else "</code></pre>")
            continue
        if in_code:
            out.append(_html.escape(line))
            continue
        head = _MD_HEAD.match(line)
        if head:
            level = min(3, max(2, len(head.group(1))))
            out.append(f"<h{level}>{_html.escape(head.group(2).strip())}</h{level}>")
            continue
        item = _MD_ITEM.match(line)
        if item:
            out.append(f"<li>{_html.escape(item.group(1).strip())}</li>")
            continue
        out.append(line)
    return "\n".join(out)
