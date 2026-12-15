"""The written sections, built without a model.

The deterministic extractor already finds the sentences that matter: every
requirement and review gate carries a verbatim quote and the URL it came from.
This module turns those into the four sections the page renders, so a run with
no model at all still produces a complete guide. The model, when it answers, may
only restate these findings in plainer language; it is never the only source of
a section.

Each finding keeps its source URL and, where the extractor found one, the
verbatim sentence, so the same evidence firewall applies to a written section as
to a quote.
"""

from __future__ import annotations

from typing import List

from .contracts import Finding, InvestigationResult, Section
from .steps import steps_as_text

# Which requirement topics belong in which section. Anything not named here is a
# configuration step, which is the section a reader needs first.
REVIEW_TOPICS = {
    "app_review",
    "business_verification",
    "security_review",
    "domain_verification",
    "marketplace_listing",
    "admin_consent",
    "test_users",
}
GOTCHA_TOPICS = {
    "privacy_policy",
    "terms_of_service",
    "demo_video",
    "paid_plan",
}
SCOPE_TOPICS = {"scope_approval"}

SECTION_ORDER = ("configure", "scopes", "review_gate", "gotchas")


def _finding(text: str, url: str, quote: str | None) -> Finding | None:
    text = " ".join((text or "").split())
    if len(text) < 12 or not url:
        return None
    return Finding(text=text, source_url=url, quote=(" ".join(quote.split()) if quote else None))


def deterministic_sections(result: InvestigationResult) -> List[Section]:
    """The four sections, from the extractor alone. Empty sections are omitted."""
    guide = getattr(result, "guide", None)
    if guide is None:
        return []

    buckets: dict[str, List[Finding]] = {name: [] for name in SECTION_ORDER}

    for requirement in guide.requirements:
        topic = (requirement.topic or "").strip().lower()
        if topic in SCOPE_TOPICS:
            section = "scopes"
        elif topic in REVIEW_TOPICS:
            section = "review_gate"
        elif topic in GOTCHA_TOPICS:
            section = "gotchas"
        else:
            section = "configure"
        finding = _finding(
            requirement.why_it_matters or requirement.name,
            requirement.quote.url,
            requirement.quote.text,
        )
        if finding is not None:
            buckets[section].append(finding)

    # The page's own structure: headings that name a task, the actions under them.
    # These carry the page URL and no quote, which is a weaker claim than a
    # requirement and renders as one.
    for step in getattr(result, "steps", []) or []:
        finding = _finding(steps_as_text(step), step.url, None)
        if finding is not None:
            buckets["configure"].append(finding)

    for gate in guide.gates:
        finding = _finding(
            gate.trigger or gate.name,
            gate.quote.url,
            gate.quote.text,
        )
        if finding is not None:
            buckets["review_gate"].append(finding)

    sections: List[Section] = []
    for name in SECTION_ORDER:
        findings = _dedupe(buckets[name])
        if findings:
            sections.append(Section(name=name, findings=findings))
    return sections


def _dedupe(findings: List[Finding]) -> List[Finding]:
    seen: set[str] = set()
    out: List[Finding] = []
    for finding in findings:
        key = (finding.quote or finding.text).strip().lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(finding)
    return out


def merge(model_sections: List[Section], base_sections: List[Section]) -> List[Section]:
    """The model's prose where it passed the verifier, the extractor everywhere else.

    The page looks the same whether or not the model answered: every section the
    extractor can fill is present either way, and the model only replaces a
    section it wrote a verified version of.
    """
    by_name = {section.name: section for section in base_sections if section.findings}
    for section in model_sections:
        if section.findings:
            by_name[section.name] = section
    ordered = [by_name[name] for name in SECTION_ORDER if name in by_name]
    extras = [section for name, section in by_name.items() if name not in SECTION_ORDER]
    return ordered + extras
