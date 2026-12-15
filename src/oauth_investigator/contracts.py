"""Pydantic contracts for every state the investigator can end in.

The point of this module is that a guide cannot exist in a half-defined shape.
Every run produces an ``InvestigationResult`` whose ``outcome`` is one of ten
explicit terminal contracts, and each contract carries the evidence that state
requires. If the evidence is missing, the state itself is different: that is why
there is no "score with no docs" shape to construct.

Invariants encoded here, not in prose:

* ``console_status`` is a ``Literal["console-test-pending"]`` with that default,
  so no code path can build a guide claiming a console test happened.
* A ``ScoredGuide`` requires at least one readable page and cannot carry the
  literal wait string unless the gate is unstated.
* ``wait not stated in docs`` is a single exported constant, used everywhere.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# The one literal string the brief asks for, in one place.
WAIT_NOT_STATED = "wait not stated in docs"

CONSOLE_STATUS = "console-test-pending"


class TerminalOutcome(str, Enum):
    """The ten contracts from the guide's matrix, in its numbering."""

    S1_MANAGED_READABLE = "S1"
    S2_MANAGED_BLOCKED = "S2"
    S3_BYO_READABLE = "S3"
    S4_BYO_BLOCKED = "S4"
    S5_NO_DOCS = "S5"
    S6_UNRESOLVED = "S6"
    S7_NORMALIZED = "S7"
    S8_NO_OAUTH = "S8"
    S9_GATE_WAIT = "S9"
    S10_GATE_NO_WAIT = "S10"


OUTCOME_LABELS: Dict[TerminalOutcome, str] = {
    TerminalOutcome.S1_MANAGED_READABLE: "Managed + readable docs",
    TerminalOutcome.S2_MANAGED_BLOCKED: "Managed + unreadable docs",
    TerminalOutcome.S3_BYO_READABLE: "Bring your own + readable docs",
    TerminalOutcome.S4_BYO_BLOCKED: "Bring your own + unreadable docs",
    TerminalOutcome.S5_NO_DOCS: "No public developer docs",
    TerminalOutcome.S6_UNRESOLVED: "Input did not resolve to an app",
    TerminalOutcome.S7_NORMALIZED: "Docs URL normalized",
    TerminalOutcome.S8_NO_OAUTH: "No OAuth support",
    TerminalOutcome.S9_GATE_WAIT: "Review gate with a stated wait",
    TerminalOutcome.S10_GATE_NO_WAIT: "Review gate with no stated wait",
}

AttemptKind = Literal[
    "ok",
    "not_found",
    "blocked",
    "cloudflare",
    "login_wall",
    "js_shell",
    "timeout",
    "dns_error",
    "robots_disallowed",
    "policy_blocked",
    "browser_unavailable",
    "redirected_offsite",
    "empty",
]

FetchTier = Literal["http", "markdown", "browser", "robots", "discovery"]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AttemptedURL(BaseModel):
    """One thing we tried, and exactly what happened.

    S2/S4 exist because of this model: an unrated guide is only honest if it can
    list every URL it tried with its HTTP or DOM status.
    """

    model_config = ConfigDict(frozen=True)

    url: str
    tier: FetchTier = "http"
    status_code: Optional[int] = None
    outcome: AttemptKind = "not_found"
    detail: str = ""
    bytes_read: int = 0
    prose_chars: int = 0
    elapsed_ms: int = 0
    final_url: Optional[str] = None

    @property
    def human_status(self) -> str:
        if self.status_code is not None:
            return f"HTTP {self.status_code} ({self.outcome})"
        return self.outcome


class FetchedPage(BaseModel):
    """A page whose text we actually read."""

    model_config = ConfigDict(frozen=True)

    url: str          # the human page a reader should land on
    title: str = ""
    # Page text is used for extraction only and is never serialised: provider
    # docs contain example credentials (Slack publishes xoxb- sample tokens) and
    # a committed artifact must not carry them.
    text: str = Field(default="", exclude=True)
    prose_chars: int
    # Where the text was actually read from when it differs (a markdown variant
    # or an article-body endpoint). Citations always use ``url``.
    text_url: str = ""
    tier: FetchTier = "http"
    content_hash: str = ""
    is_docs_host: bool = False
    # Raw HTML kept for link discovery only; never serialised into a guide.
    raw: str = Field(default="", exclude=True)

    @property
    def sentences_source(self) -> str:
        return self.text


class EvidenceQuote(BaseModel):
    """A verbatim sentence from the provider's own docs host, plus its anchor."""

    model_config = ConfigDict(frozen=True)

    text: str
    url: str
    fragment_url: str
    page_title: str = ""
    tier: FetchTier = "http"
    kind: Literal["requirement", "gate", "non_oauth", "wait"] = "requirement"
    topic: Optional[str] = None

    @field_validator("text")
    @classmethod
    def _no_ellipsis_padding(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("a quote cannot be empty")
        if cleaned.startswith("...") or cleaned.endswith("..."):
            raise ValueError("a quote must be a complete sentence, not a trimmed fragment")
        return cleaned


class Requirement(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    topic: str
    quote: EvidenceQuote
    why_it_matters: str


class WaitClaim(BaseModel):
    """The S9/S10 decision, with the exact figure when the docs state one."""

    model_config = ConfigDict(frozen=True)

    status: Literal["stated", "not_stated"]
    phrase: Optional[str] = None
    days: Optional[int] = None
    quote: Optional[EvidenceQuote] = None
    reason: str = ""

    @model_validator(mode="after")
    def _consistent(self) -> "WaitClaim":
        if self.status == "stated" and (not self.phrase or self.days is None):
            raise ValueError("a stated wait needs both the quoted phrase and a day count")
        if self.status == "not_stated" and self.phrase:
            raise ValueError("an unstated wait must not carry a phrase")
        return self

    @property
    def display(self) -> str:
        return self.phrase if self.status == "stated" and self.phrase else WAIT_NOT_STATED


class ReviewGate(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    quote: EvidenceQuote
    wait: WaitClaim
    trigger: str


class ComposioProbe(BaseModel):
    """The managed-catalog probe. Keyless: it reads the public toolkit page."""

    model_config = ConfigDict(frozen=True)

    app_slug: str
    slug_checked: str
    url: str
    http_status: Optional[int] = None
    managed_oauth: Optional[bool] = None
    auth_schemes: List[str] = Field(default_factory=list)
    checked_at: datetime = Field(default_factory=_utcnow)
    cache_hit: bool = False
    note: str = ""

    @property
    def supports_oauth(self) -> Optional[bool]:
        if not self.auth_schemes:
            return None
        return any("OAUTH" in scheme.upper() for scheme in self.auth_schemes)


class Difficulty(BaseModel):
    model_config = ConfigDict(frozen=True)

    score: int = Field(ge=1, le=5)
    label: Literal["Easy", "Medium", "Hard"]
    reasons: List[str]


class FactGraph(BaseModel):
    """Everything a summary sentence is allowed to contain.

    The claim verifier diffs generated prose against this graph. A number or
    entity that is not here means the prose is rejected and the verbatim quotes
    render instead.
    """

    numbers: List[str] = Field(default_factory=list)
    entities: List[str] = Field(default_factory=list)
    requirement_count: int = 0
    gate_count: int = 0
    wait_display: str = WAIT_NOT_STATED
    managed_label: str = ""
    app_name: str = ""


class Summary(BaseModel):
    text: str
    verified: bool
    reverted: bool = False
    rejected_tokens: List[str] = Field(default_factory=list)


class TraceStep(BaseModel):
    """One line of the audit trace: what ran, what it cost, what it proved."""

    stage: str
    detail: str
    elapsed_ms: int = 0
    evidence: List[str] = Field(default_factory=list)


class Timing(BaseModel):
    total_ms: int = 0
    stages: Dict[str, int] = Field(default_factory=dict)


class DocsRead(BaseModel):
    pages: List[FetchedPage] = Field(default_factory=list)
    attempts: List[AttemptedURL] = Field(default_factory=list)
    readable: bool = False
    block_reason: Optional[str] = None
    browser_tier_used: bool = False
    browser_tier_reason: str = ""

    @property
    def page_urls(self) -> List[str]:
        return [page.url for page in self.pages]


class AppIdentity(BaseModel):
    raw_input: str
    input_kind: Literal["name", "url"]
    name: str = ""
    slug: str = ""
    canonical_domain: str = ""
    docs_hosts: List[str] = Field(default_factory=list)
    # Registrable domains evidence may come from: the app's own domain, the
    # domains its docs seeds live on, and any explicit corporate docs domain.
    allowed_roots: List[str] = Field(default_factory=list)
    normalized_from: Optional[str] = None
    resolved: bool = False
    note: str = ""


class ScoredGuide(BaseModel):
    """The S1/S3 (and S9/S10) payload."""

    difficulty: Difficulty
    requirements: List[Requirement] = Field(default_factory=list)
    gates: List[ReviewGate] = Field(default_factory=list)
    agent_can_do: List[str] = Field(default_factory=list)
    human_must_do: List[str] = Field(default_factory=list)
    setup_estimate: str = ""

    @model_validator(mode="after")
    def _gate_blocks_easy(self) -> "ScoredGuide":
        if self.gates and self.difficulty.label == "Easy":
            raise ValueError("a guide that names a review gate cannot score Easy")
        return self


class Finding(BaseModel):
    """One synthesised sentence, tied to the source it came from."""

    model_config = ConfigDict(frozen=True)

    text: str
    source_url: str
    quote: Optional[str] = None


class Section(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    findings: List[Finding] = Field(default_factory=list)


class Synthesis(BaseModel):
    """Gemini's reading of the corpus, with every claim verified against it."""

    available: bool = False
    provider: str = "none"
    model: str = ""
    sections: List[Section] = Field(default_factory=list)
    unestablished: List[str] = Field(default_factory=list)
    dropped: List[str] = Field(default_factory=list)
    note: str = ""

    @property
    def finding_count(self) -> int:
        return sum(len(section.findings) for section in self.sections)


class Step(BaseModel):
    """One task read from a docs page's structure: a heading, its actions, its URL."""

    model_config = ConfigDict(frozen=True)

    heading: str
    items: List[str] = Field(default_factory=list)
    code: Optional[str] = None
    url: str


class InvestigationResult(BaseModel):
    """The single object every run returns, batch or live."""

    app: AppIdentity
    outcome: TerminalOutcome
    base_state: TerminalOutcome
    probe: ComposioProbe
    docs: DocsRead
    guide: Optional[ScoredGuide] = None
    non_oauth_quote: Optional[EvidenceQuote] = None
    facts: FactGraph
    summary: Optional[Summary] = None
    synthesis: Optional[Synthesis] = None
    trace: List[TraceStep] = Field(default_factory=list)
    timing: Timing = Field(default_factory=Timing)
    uncertainties: List[str] = Field(default_factory=list)
    steps: List[Step] = Field(default_factory=list)
    # What the app actually authenticates with, read from the probe and the docs:
    # OAuth 2.0, API key, bearer token, basic auth, JWT or an MCP server. The guide
    # adapts to this rather than assuming OAuth.
    auth_type: str = ""
    console_status: Literal["console-test-pending"] = CONSOLE_STATUS
    generated_at: datetime = Field(default_factory=_utcnow)
    schema_version: str = "1.0"

    @model_validator(mode="after")
    def _contract_per_state(self) -> "InvestigationResult":
        scored = {
            TerminalOutcome.S1_MANAGED_READABLE,
            TerminalOutcome.S3_BYO_READABLE,
            TerminalOutcome.S9_GATE_WAIT,
            TerminalOutcome.S10_GATE_NO_WAIT,
        }
        if self.outcome in scored:
            if self.guide is None:
                raise ValueError(f"{self.outcome} requires a scored guide")
            if not self.docs.readable:
                raise ValueError(f"{self.outcome} requires readable documentation")
        if self.outcome in {
            TerminalOutcome.S2_MANAGED_BLOCKED,
            TerminalOutcome.S4_BYO_BLOCKED,
            TerminalOutcome.S5_NO_DOCS,
        }:
            if self.guide is not None:
                raise ValueError(f"{self.outcome} must not carry a score")
            if not self.docs.attempts:
                raise ValueError(f"{self.outcome} must list every attempted URL")
        if self.outcome is TerminalOutcome.S8_NO_OAUTH and self.non_oauth_quote is None:
            raise ValueError("S8 requires a quote confirming non-OAuth")
        return self

    @property
    def outcome_label(self) -> str:
        return OUTCOME_LABELS[self.outcome]
