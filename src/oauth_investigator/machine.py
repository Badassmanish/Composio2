"""The 10-scenario state machine.

Every run walks the same explicit path and terminates in exactly one contract:

    input -> resolve (S7 / S6) -> Composio probe -> docs read -> auth check
          -> S8 | (S1|S3) with gate overlay S9/S10 | S2/S4 | S5

The transitions are plain code with no retry loops: a stage either produces
evidence or it produces a recorded failure, and a failure routes to an Unrated
state instead of being retried until the clock runs out. A hard deadline exists
so a slow host degrades the run rather than hanging it.

S7 is a normalization state, not a terminal one: the guide's own matrix says
"S7 -> Normalized -> S1-S10", so the result records ``app.normalized_from == "S7"``
and then the downstream terminal state. S9/S10 are gate overlays on a scored
guide, with the underlying S1/S3 kept in ``base_state``.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from .composio import ComposioCatalog
from .contracts import (
    WAIT_NOT_STATED,
    AppIdentity,
    Difficulty,
    ComposioProbe,
    DocsRead,
    InvestigationResult,
    ScoredGuide,
    TerminalOutcome,
    TraceStep,
    Timing,
)
from .steps import extract_steps
from .extract import extract, score_difficulty, wait_display
from .fetch import Fetcher
from .rephrase import build_facts, render_summary, verify
from .resolve import discover, discover_review_pages, resolve
from .seeds import composio_slug, extra_domains, seed_docs

AGENT_CAN_DO = (
    "Read the provider's documentation and quote every obligation it states.",
    "Draft the app description, scope justification and privacy-policy checklist.",
    "Prepare the demo-video script and the reviewer-facing test instructions.",
    "Poll the console for review status and diff the docs weekly for new gates.",
)

HUMAN_MUST_DO = (
    "Create the OAuth app in the provider's console with your own account.",
    "Accept the provider's developer agreement on behalf of the organisation.",
    "Record the demo video and submit the app for review.",
    "Answer reviewer questions and rotate the client secret yourself.",
)


@dataclass
class Deps:
    fetcher: Fetcher
    catalog: ComposioCatalog


def investigate(
    raw: str,
    deps: Deps,
    seeds: Optional[Sequence[str]] = None,
    extra: Sequence[str] = (),
    deadline_s: float = 52.0,
) -> InvestigationResult:
    started = time.monotonic()
    trace: List[TraceStep] = []
    uncertainties: List[str] = []
    stage_times: dict[str, int] = {}

    def stage(name: str, started_at: float) -> None:
        stage_times[name] = int((time.monotonic() - started_at) * 1000)

    def over_deadline() -> bool:
        return (time.monotonic() - started) > deadline_s

    # 1. Resolve ------------------------------------------------------------
    t0 = time.monotonic()
    identity, seed_urls, resolve_attempts = resolve(raw, deps.fetcher)
    if seeds:
        seed_urls = list(dict.fromkeys([*seed_urls, *seeds]))
    stage("resolve", t0)
    trace.append(
        TraceStep(
            stage="resolve",
            detail=identity.note or f"resolved '{raw}' to {identity.name or 'nothing'} ({identity.canonical_domain or 'no domain'})",
            elapsed_ms=stage_times["resolve"],
            evidence=[identity.canonical_domain] if identity.canonical_domain else [],
        )
    )

    if not identity.resolved:
        probe = ComposioProbe(
            app_slug=identity.slug,
            slug_checked=composio_slug(identity.slug),
            url="",
            http_status=None,
            managed_oauth=None,
            note="not probed: the input did not resolve to an app",
        )
        docs = DocsRead(attempts=list(resolve_attempts), readable=False, block_reason="unresolved_input")
        trace.append(
            TraceStep(stage="terminate", detail="input did not resolve to an identifiable app; echoing it back", elapsed_ms=0)
        )
        return _finish(
            identity=identity,
            outcome=TerminalOutcome.S6_UNRESOLVED,
            base_state=TerminalOutcome.S6_UNRESOLVED,
            probe=probe,
            docs=docs,
            guide=None,
            non_oauth=None,
            trace=trace,
            uncertainties=["The input was not recognised as an app name or a documentation URL; no nearest brand name was guessed."],
            stage_times=stage_times,
            started=started,
        )

    # 2. Composio managed probe --------------------------------------------
    t0 = time.monotonic()
    try:
        probe = deps.catalog.probe(identity.slug, composio_slug(identity.slug))
    except Exception as exc:  # noqa: BLE001 - a failed probe is evidence of nothing
        probe = ComposioProbe(
            app_slug=identity.slug,
            slug_checked=composio_slug(identity.slug),
            url="",
            http_status=None,
            managed_oauth=None,
            note=f"probe failed: {type(exc).__name__}: {exc}",
        )
        uncertainties.append(
            f"The Composio catalog probe failed ({type(exc).__name__}), so managed-vs-BYO is unconfirmed and treated as BYO."
        )
    stage("probe", t0)
    trace.append(
        TraceStep(
            stage="probe",
            detail=(
                f"Composio toolkit '{probe.slug_checked}' -> {probe.http_status or 'no response'}; "
                f"managed OAuth: {'yes' if probe.managed_oauth else ('no' if probe.managed_oauth is False else 'unknown')}; "
                f"auth schemes: {', '.join(probe.auth_schemes) or 'none listed'}"
            ),
            elapsed_ms=stage_times["probe"],
            evidence=[probe.url] if probe.url else [],
        )
    )
    if probe.managed_oauth is None:
        uncertainties.append(
            f"Composio's toolkit page for '{probe.slug_checked}' was not found, so managed-vs-BYO is treated as BYO and flagged."
        )

    # 3. Read the docs ------------------------------------------------------
    t0 = time.monotonic()
    try:
        docs = discover(identity, deps.fetcher, seeds=seed_urls, extra=extra, budget_seconds=max(4.0, deadline_s - 6))
    except Exception as exc:  # noqa: BLE001 - the run must still terminate in a state
        docs = DocsRead(
            attempts=list(resolve_attempts),
            readable=False,
            block_reason=f"fetch_error:{type(exc).__name__}",
        )
        uncertainties.append(
            f"Reading the provider's documentation failed with {type(exc).__name__}: {exc}. "
            "The run is Unrated rather than scored, and every URL tried before the failure is listed."
        )
    docs.attempts = [*resolve_attempts, *docs.attempts]
    stage("docs", t0)
    cache = getattr(deps.fetcher, "cache", None)
    if cache is not None:
        trace.append(
            TraceStep(
                stage="cache",
                detail=(
                    f"per-investigation fetch cache: {cache.hits} hit(s), {cache.misses} miss(es). "
                    "Nothing is cached across requests and the library is never read."
                ),
                elapsed_ms=0,
            )
        )
    trace.append(
        TraceStep(
            stage="docs",
            detail=(
                f"{len(docs.pages)} readable page(s) of {len(docs.attempts)} tried; "
                f"block reason: {docs.block_reason or 'none'}"
            ),
            elapsed_ms=stage_times["docs"],
            evidence=docs.page_urls,
        )
    )
    if any(a.outcome in ("js_shell", "login_wall", "cloudflare", "blocked") for a in docs.attempts):
        uncertainties.append(f"Browser tier unavailable: {docs.browser_tier_reason}")

    # 4. Auth mechanism, then the state decision ----------------------------
    t0 = time.monotonic()
    try:
        extraction = extract(docs.pages, tuple(identity.allowed_roots), ())
    except Exception as exc:  # noqa: BLE001
        from .extract import Extraction

        extraction = Extraction(pages_read=docs.page_urls)
        uncertainties.append(
            f"Extraction failed with {type(exc).__name__}: {exc}. No requirement is claimed from these pages."
        )
    stage("extract", t0)
    trace.append(
        TraceStep(
            stage="extract",
            detail=(
                f"{len(extraction.requirements)} requirement(s), {len(extraction.gates)} gate(s), "
                f"{len(extraction.dropped)} candidate(s) rejected by the firewall, "
                f"{extraction.generic_mechanics_seen} generic-OAuth sentence(s) ignored"
            ),
            elapsed_ms=stage_times["extract"],
            evidence=[d.reason for d in extraction.dropped][:12],
        )
    )

    # One extra hop, only when the gate picture is still empty: the review page is
    # usually linked from the OAuth page rather than being it.
    if docs.readable and not any(g.wait.status == "stated" for g in extraction.gates) and not over_deadline():
        t_hop = time.monotonic()
        try:
            hop_pages, hop_attempts = discover_review_pages(identity, docs, deps.fetcher)
        except Exception as exc:  # noqa: BLE001
            hop_pages, hop_attempts = [], []
            uncertainties.append(f"The review-page hop failed with {type(exc).__name__}: {exc}.")
        docs.attempts.extend(hop_attempts)
        if hop_pages:
            docs.pages.extend(hop_pages)
            try:
                extraction = extract(docs.pages, tuple(identity.allowed_roots), ())
            except Exception as exc:  # noqa: BLE001
                uncertainties.append(f"Re-extraction after the review hop failed with {type(exc).__name__}.")
        stage("review_hop", t_hop)
        trace.append(
            TraceStep(
                stage="review_hop",
                detail=(
                    f"{len(hop_pages)} review page(s) read of {len(hop_attempts)} tried"
                    if hop_attempts
                    else "no review or verification page linked from the pages read"
                ),
                elapsed_ms=stage_times["review_hop"],
                evidence=[p.url for p in hop_pages],
            )
        )

    # A key-based auth sentence exists on almost every docs site. It is only
    # evidence when the catalog says the app has no OAuth scheme at all.
    if probe.supports_oauth is not False:
        extraction.non_oauth = None

    managed = bool(probe.managed_oauth)
    outcome, base_state = _decide(docs, probe, extraction, managed, has_steps=bool(extract_steps(docs.pages)))
    trace.append(
        TraceStep(
            stage="decide",
            detail=f"terminal state {outcome.value} ({outcome.name.lower().replace('_', ' ')})",
            elapsed_ms=0,
        )
    )

    guide: Optional[ScoredGuide] = None
    if outcome in (
        TerminalOutcome.S1_MANAGED_READABLE,
        TerminalOutcome.S3_BYO_READABLE,
        TerminalOutcome.S9_GATE_WAIT,
        TerminalOutcome.S10_GATE_NO_WAIT,
    ):
        score, label, reasons = score_difficulty(extraction.requirements, extraction.gates)
        guide = ScoredGuide(
            difficulty=Difficulty(score=score, label=label, reasons=reasons),
            requirements=extraction.requirements,
            gates=extraction.gates,
            agent_can_do=list(AGENT_CAN_DO),
            human_must_do=list(HUMAN_MUST_DO),
            setup_estimate=_setup_estimate(len(extraction.requirements), len(extraction.gates)),
        )
        if not extraction.requirements and not extraction.gates:
            uncertainties.append(
                "Nothing in the provider's own words described an extra requirement beyond standard OAuth; the guide says so rather than inventing one."
            )
        if extraction.gates and all(g.wait.status == "not_stated" for g in extraction.gates):
            uncertainties.append(f"No wait figure is stated in the provider's docs, so the guide reports '{WAIT_NOT_STATED}'.")

    if outcome in (TerminalOutcome.S2_MANAGED_BLOCKED, TerminalOutcome.S4_BYO_BLOCKED, TerminalOutcome.S5_NO_DOCS) and not docs.attempts:
        from .contracts import AttemptedURL

        docs.attempts.append(
            AttemptedURL(
                url=identity.canonical_domain or raw,
                outcome="blocked",
                detail=f"no page could be attempted ({docs.block_reason or 'unknown'})",
            )
        )

    if outcome in (TerminalOutcome.S2_MANAGED_BLOCKED, TerminalOutcome.S4_BYO_BLOCKED, TerminalOutcome.S5_NO_DOCS):
        uncertainties.append(
            "No score is given: an app whose documentation could not be read is not an easy app. Every URL tried is listed with its status."
        )

    return _finish(
        identity=identity,
        outcome=outcome,
        base_state=base_state,
        probe=probe,
        docs=docs,
        guide=guide,
        non_oauth=extraction.non_oauth,
        trace=trace,
        uncertainties=uncertainties,
        stage_times=stage_times,
        started=started,
        requirements=extraction.requirements,
        gates=extraction.gates,
        pages_read=len(docs.pages),
    )


_SCHEME_LABELS = (
    ("OAUTH", "OAuth 2.0"),
    ("BEARER", "Bearer token"),
    ("APIKEY", "API key"),
    ("API_KEY", "API key"),
    ("BASIC", "Basic auth"),
    ("JWT", "JWT"),
)


def _auth_type(probe: ComposioProbe, docs: DocsRead) -> str:
    """What this app authenticates with, from the probe first, then the pages read."""
    for scheme in probe.auth_schemes or []:
        upper = scheme.upper()
        for marker, label in _SCHEME_LABELS:
            if marker in upper:
                return label
    text = " ".join((page.text or "")[:6000] for page in docs.pages[:3]).lower()
    if "mcp server" in text or "model context protocol" in text:
        return "MCP server"
    for needle, label in (
        ("api key", "API key"),
        ("bearer token", "Bearer token"),
        ("basic auth", "Basic auth"),
        ("personal access token", "Personal access token"),
        ("jwt", "JWT"),
        ("oauth", "OAuth 2.0"),
    ):
        if needle in text:
            return label
    return ""


def _decide(
    docs: DocsRead,
    probe: ComposioProbe,
    extraction,
    managed: bool,
    has_steps: bool = False,
) -> Tuple[TerminalOutcome, TerminalOutcome]:
    base = TerminalOutcome.S1_MANAGED_READABLE if managed else TerminalOutcome.S3_BYO_READABLE
    blocked = TerminalOutcome.S2_MANAGED_BLOCKED if managed else TerminalOutcome.S4_BYO_BLOCKED

    if not docs.readable:
        if docs.block_reason == "no_docs_surface":
            return TerminalOutcome.S5_NO_DOCS, TerminalOutcome.S5_NO_DOCS
        return blocked, blocked

    # "No OAuth" is not the end of the road any more: an API-key, bearer or MCP app
    # still needs a working integration guide, built from the same evidence. S8 is
    # kept for the case where the docs say it is not OAuth and nothing else was
    # found to guide with.
    if probe.supports_oauth is False and extraction.non_oauth is not None:
        if not (extraction.requirements or extraction.gates or has_steps):
            return TerminalOutcome.S8_NO_OAUTH, TerminalOutcome.S8_NO_OAUTH

    if extraction.gates:
        if any(g.wait.status == "stated" for g in extraction.gates):
            return TerminalOutcome.S9_GATE_WAIT, base
        return TerminalOutcome.S10_GATE_NO_WAIT, base
    return base, base


def _setup_estimate(requirements: int, gates: int) -> str:
    hours = 0.25 + 0.08 * requirements + 0.15 * gates
    minutes = max(10, int(round(hours * 60 / 5.0)) * 5)
    if minutes < 60:
        return f"~{minutes} mins"
    return f"~{minutes // 60}h {minutes % 60:02d}m"


def _finish(
    *,
    identity: AppIdentity,
    outcome: TerminalOutcome,
    base_state: TerminalOutcome,
    probe: ComposioProbe,
    docs: DocsRead,
    guide: Optional[ScoredGuide],
    non_oauth,
    trace: List[TraceStep],
    uncertainties: List[str],
    stage_times: dict,
    started: float,
    requirements: Sequence = (),
    gates: Sequence = (),
    pages_read: int = 0,
) -> InvestigationResult:
    steps = extract_steps(docs.pages)
    auth_type = _auth_type(probe, docs)
    provider_host = ""
    if docs.pages:
        from urllib.parse import urlparse

        provider_host = (urlparse(docs.pages[0].url).hostname or "").lower()
    provider_host = provider_host or identity.canonical_domain or (identity.docs_hosts[0] if identity.docs_hosts else "")
    facts = build_facts(
        app_name=identity.name or identity.raw_input,
        managed=bool(probe.managed_oauth),
        requirements=requirements,
        gates=gates,
        pages_read=pages_read,
        provider_host=provider_host,
        auth_type=auth_type,
    )
    summary = None
    if guide is not None:
        text = render_summary(facts, provider_host, guide.difficulty.label)
        summary = verify(text, facts)
        trace.append(
            TraceStep(
                stage="verify",
                detail=(
                    "summary accepted: every number and entity is in the fact graph"
                    if summary.verified
                    else f"summary rejected and reverted to verbatim quotes: {', '.join(summary.rejected_tokens)}"
                ),
                elapsed_ms=0,
            )
        )
    total = int((time.monotonic() - started) * 1000)
    return InvestigationResult(
        app=identity,
        outcome=outcome,
        base_state=base_state,
        probe=probe,
        docs=docs,
        guide=guide,
        non_oauth_quote=non_oauth,
        facts=facts,
        summary=summary,
        trace=trace,
        timing=Timing(total_ms=total, stages=stage_times),
        uncertainties=uncertainties,
        steps=steps,
        auth_type=auth_type,
    )
