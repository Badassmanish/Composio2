"""Synthesis: provider-specific guidance from the pages we actually fetched.

The deterministic extractor stays the floor. This layer is allowed to be useful
across the whole corpus - forum posts, integration write-ups, the provider's own
docs - but every sentence it produces must carry the URL it came from, and the
verifier checks that claim against that source before the sentence is shown.

Rules enforced after generation, not asked for politely in the prompt:

* the cited URL must be a source in the corpus;
* any number in the sentence must appear in that source (or in the fact graph);
* a quoted string must be a substring of that source's text;
* anything without a source is dropped and counted, never rendered as fact.

A finding that fails becomes an "unestablished" line instead of a claim.
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Dict, List, Optional, Tuple

import httpx

from .contracts import (
    Finding,
    InvestigationResult,
    Section,
    Synthesis,
)
from .research import Corpus
from .sections import deterministic_sections, merge

# Ordered: first one that answers wins. Free-tier flash models occasionally return
# 503 under load, so a single model would make synthesis look broken.
GEMINI_MODELS = ("gemini-flash-lite-latest", "gemini-flash-latest", "gemini-3.8-flash")
GEMINI_MODEL = GEMINI_MODELS[0]
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

SYSTEM = """You are an integration analyst. You answer one question for a developer:
what does it take to get this app's OAuth working in production?

You are given SOURCES (fetched pages, each with a URL) and a FACT GRAPH produced by
a deterministic extractor. Write findings that a developer can act on.

Hard rules:
1. Every finding must cite exactly one source_url from SOURCES.
2. Only state what that source says. No outside knowledge, no typical values, no guesses.
3. Never state a duration, number, scope name or product name that is not in that source.
4. If something a developer needs is not in the sources, put it in "unestablished" as a
   short question, not as a claim.
5. Prefer the provider's own docs over third-party pages when both say something.
6. Quotes must be copied exactly from the source text, or omitted.

Sections, each with findings (omit a section only if the sources say nothing for it):
- verdict: 1-3 findings on the overall shape (managed vs BYO, review needed or not).
- configure: what must be set up before tokens flow (app registration, credentials, domains).
- scopes: what scopes or permissions the sources mention and what they gate.
- review_gate: any review, verification, audit or approval step, and its stated wait if any.
- gotchas: things that get developers rejected or stuck.

Return JSON only:
{"sections":[{"name":"verdict","findings":[{"text":"...","source_url":"...","quote":"..."}]}],
 "unestablished":["..."]}
"""


def gemini_key() -> Optional[str]:
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    return key or None


def _facts_block(result: InvestigationResult) -> str:
    lines = [
        f"app: {result.app.name} ({result.app.canonical_domain})",
        f"state: {result.outcome.value} {result.outcome_label}",
        f"composio managed oauth: {result.probe.managed_oauth}",
        f"auth schemes listed by composio: {', '.join(result.probe.auth_schemes) or 'none'}",
    ]
    if result.guide:
        for requirement in result.guide.requirements:
            lines.append(f"requirement ({requirement.topic}): {requirement.quote.text} [{requirement.quote.url}]")
        for gate in result.guide.gates:
            lines.append(f"gate ({gate.name}): {gate.quote.text} [{gate.quote.url}] wait={gate.wait.display}")
    for note in result.uncertainties:
        lines.append(f"uncertainty: {note}")
    return "\n".join(lines)


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def _numbers(text: str) -> List[str]:
    return re.findall(r"\d+(?:[.,]\d+)?", text or "")


def verify_finding(finding: Finding, corpus: Corpus, allowed_numbers: set[str]) -> Optional[str]:
    """Return a rejection reason, or None when the finding is supported."""
    if not finding.source_url:
        return "no_source"
    if finding.source_url not in corpus.urls():
        return "source_not_in_corpus"
    source_text = corpus.text_for(finding.source_url)
    if not source_text:
        return "source_text_missing"
    haystack = _normalise(source_text)
    if finding.quote:
        if _normalise(finding.quote) not in haystack:
            return "quote_not_in_source"
    for number in _numbers(finding.text):
        if number in allowed_numbers:
            continue
        if number not in haystack:
            return f"number_not_in_source:{number}"
    return None


def synthesize(
    result: InvestigationResult,
    corpus: Corpus,
    timeout: float = 45.0,
) -> Synthesis:
    key = gemini_key()
    if not key:
        return Synthesis(
            available=False,
            provider="none",
            model="",
            sections=deterministic_sections(result),
            note="No synthesis key is configured, so the sections come from the deterministic extractor.",
        )
    if not corpus.sources:
        return Synthesis(
            available=False,
            provider="gemini",
            model=GEMINI_MODEL,
            sections=deterministic_sections(result),
            note="No sources were fetched, so nothing was polished; the sections come from the deterministic extractor.",
        )

    base_sections = deterministic_sections(result)

    prompt = (
        f"FACT GRAPH\n{_facts_block(result)}\n\n"
        f"SOURCES\n{corpus.context_block()}\n\n"
        "Write the JSON now."
    )
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json", "maxOutputTokens": 900},
    }
    data = None
    used_model = ""
    last_status = None
    deadline = time.monotonic() + timeout
    try:
        with httpx.Client(timeout=timeout) as client:
            for model in GEMINI_MODELS:
                for attempt in range(2):
                    remaining = deadline - time.monotonic()
                    if remaining <= 2:
                        break
                    try:
                        response = client.post(
                            GEMINI_URL.format(model=model),
                            params={"key": key},
                            json=payload,
                            timeout=min(timeout, remaining),
                        )
                    except httpx.HTTPError as exc:  # a slow or dropped model falls through to the next one
                        last_status = type(exc).__name__
                        if attempt == 0:
                            continue
                        break
                    last_status = response.status_code
                    if response.status_code == 200:
                        body = response.json()
                        text = body["candidates"][0]["content"]["parts"][0]["text"]
                        data = json.loads(text)
                        used_model = model
                        break
                    if response.status_code in (429, 503) and attempt == 0:
                        continue
                    break
                if data is not None:
                    break
    except Exception as exc:  # noqa: BLE001 - synthesis is an enhancement, never a dependency
        return Synthesis(
            available=False,
            provider="gemini",
            model=used_model or GEMINI_MODEL,
            sections=base_sections,
            note=(
                f"Polish failed ({type(exc).__name__}): the model did not answer within {int(timeout)}s on any model tried, "
                "so the written sections (what you must configure, scopes, gotchas) are missing. "
                "The verdict and sections below come from the deterministic extraction, not from the model."
            ),
        )
    if data is None:
        return Synthesis(
            available=False,
            provider="gemini",
            model=used_model or GEMINI_MODEL,
            sections=base_sections,
            note=f"Polish failed (HTTP {last_status} on every model tried); the sections come from the deterministic extractor.",
        )

    allowed_numbers = set(result.facts.numbers)
    sections: List[Section] = []
    dropped: List[str] = []
    for raw_section in data.get("sections", [])[:5]:
        name = str(raw_section.get("name", "")).strip().lower()
        findings: List[Finding] = []
        for raw in raw_section.get("findings", [])[:6]:
            finding = Finding(
                text=str(raw.get("text", "")).strip(),
                source_url=str(raw.get("source_url", "")).strip(),
                quote=(str(raw.get("quote", "")).strip() or None),
            )
            if len(finding.text) < 12:
                continue
            reason = verify_finding(finding, corpus, allowed_numbers)
            if reason:
                dropped.append(f"{reason}: {finding.text[:120]}")
                continue
            findings.append(finding)
        if findings:
            sections.append(Section(name=name or "findings", findings=findings))

    unestablished = [str(item)[:240] for item in data.get("unestablished", [])[:6]]
    return Synthesis(
        available=True,
        provider="gemini",
        model=used_model or GEMINI_MODEL,
        sections=merge(sections, base_sections),
        unestablished=unestablished,
        dropped=dropped,
        note=f"{len(sections)} sections from {len(corpus.sources)} sources; {len(dropped)} claim(s) rejected by the verifier.",
    )
