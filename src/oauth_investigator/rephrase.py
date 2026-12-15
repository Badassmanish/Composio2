"""Optional rephrasing, with a claim verifier that can veto it.

The summary is rendered from a JSON fact graph by a deterministic template. There
is no model in the default path: a local model (Ollama) is the guide's optional
layer and is not needed, because the template can only say what the facts say.

Whatever produces the prose - template today, a local model if someone enables
one - the verifier runs afterwards. It extracts every number and every capitalised
entity from the prose and rejects the whole sentence if any token is absent from
the fact graph. A rejected rephrase falls back to verbatim quotes, which cannot
contain an invented fact because they are copied from the page.
"""

from __future__ import annotations

import re
from typing import List, Sequence

from .contracts import WAIT_NOT_STATED, FactGraph, Requirement, ReviewGate, Summary

_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_CAPITALISED = re.compile(r"\b[A-Z][A-Za-z0-9&.'\-]{2,}\b")

# Words the template itself is allowed to use. Anything else capitalised must be
# an entity from the fact graph.
_TEMPLATE_WORDS = {
    "OAuth", "Composio", "Provider", "Review", "Setup", "This", "The", "Docs",
    "Guide", "Console", "Test", "Pending", "Requirements", "Requirement", "Wait",
    "Not", "Stated", "Read", "No", "Yes", "Managed", "Bring", "Your", "Own",
    "Easy", "Medium", "Hard", "Unrated", "Pages", "Page", "Gate", "Gates",
    "Approval", "Documentation", "Official", "API", "URL", "URLs", "S1", "S2",
    "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10", "Every", "One", "Two",
    "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Difficulty",
}


def build_facts(
    app_name: str,
    managed: bool | None,
    requirements: Sequence[Requirement],
    gates: Sequence[ReviewGate],
    pages_read: int,
    provider_host: str,
    auth_type: str = "",
) -> FactGraph:
    numbers: List[str] = []
    if gates:
        for gate in gates:
            if gate.wait.days is not None:
                numbers.append(str(gate.wait.days))
            if gate.wait.phrase:
                numbers.extend(_NUMBER.findall(gate.wait.phrase))
    numbers.extend([str(len(requirements)), str(len(gates)), str(pages_read)])
    entities = [app_name, provider_host]
    for requirement in requirements:
        entities.append(requirement.name)
    for gate in gates:
        entities.append(gate.name)
    wait_display = WAIT_NOT_STATED
    for gate in gates:
        if gate.wait.status == "stated" and gate.wait.phrase:
            wait_display = gate.wait.phrase
            break
    return FactGraph(
        numbers=sorted(set(numbers)),
        entities=sorted(set(entities)),
        requirement_count=len(requirements),
        gate_count=len(gates),
        wait_display=wait_display,
        managed_label=_managed_label(managed, auth_type),
        app_name=app_name,
    )


def _managed_label(managed: bool, auth_type: str) -> str:
    """The verdict line, in the app's own auth terms rather than assuming OAuth."""
    if managed:
        if auth_type and "OAuth" not in auth_type:
            return f"Composio manages this app's {auth_type} credentials"
        return "Composio manages this app's OAuth credentials"
    if auth_type and "OAuth" not in auth_type:
        return f"you bring your own {auth_type}, and the guide says where it comes from"
    return "you register your own OAuth app"


def render_summary(facts: FactGraph, provider_host: str, difficulty_label: str = "") -> str:
    """Deterministic prose. Every token here comes from the fact graph."""
    parts: List[str] = []
    parts.append(f"{facts.app_name}: {facts.managed_label}.")
    if facts.requirement_count:
        parts.append(
            f"{facts.requirement_count} provider-specific requirement"
            f"{'s' if facts.requirement_count != 1 else ''} found in {provider_host} documentation."
        )
    elif facts.gate_count:
        # Two gates and "no provider-specific requirement" reads as a contradiction.
        parts.append(
            f"No separate configuration requirement was found in {provider_host} documentation; "
            "the gates below are the provider-specific bar."
        )
    else:
        parts.append(f"No provider-specific requirement was found in {provider_host} documentation.")
    if facts.gate_count:
        parts.append(
            f"{facts.gate_count} review gate{'s' if facts.gate_count != 1 else ''} sit between development and production; "
            f"stated wait: {facts.wait_display}."
        )
    else:
        parts.append(f"No review gate was found on the pages read; stated wait: {facts.wait_display}.")
    if difficulty_label:
        parts.append(f"Difficulty {difficulty_label}.")
    return " ".join(parts)


def verify(summary_text: str, facts: FactGraph) -> Summary:
    """Reject prose containing a number or entity the facts do not support."""
    allowed_numbers = set(facts.numbers)
    allowed_entities = set(facts.entities) | _TEMPLATE_WORDS
    rejected: List[str] = []
    for number in _NUMBER.findall(summary_text):
        if number not in allowed_numbers:
            rejected.append(number)
    for token in _CAPITALISED.findall(summary_text):
        if token in allowed_entities:
            continue
        if token.lower() in facts.wait_display.lower():
            continue
        if any(token.lower() in entity.lower() for entity in facts.entities):
            continue
        rejected.append(token)
    if rejected:
        return Summary(text=summary_text, verified=False, reverted=True, rejected_tokens=sorted(set(rejected)))
    return Summary(text=summary_text, verified=True)


def summary_or_none(summary_text: str, facts: FactGraph) -> Summary:
    return verify(summary_text, facts)
