"""Strict Pydantic v2 data contracts for Composio OAuth Compass.

The contract is deliberately evidence-first: every factual field on a guide is
either backed by a quote from a source we fetched, or by a live HTTP probe, or it
is listed in `uncertainties`. Nothing is allowed to be silently asserted.
"""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field, HttpUrl, field_validator


class SourceLink(BaseModel):
    """Official documentation reference link."""

    title: str
    url: HttpUrl
    checked_at: Optional[str] = None
    status: Optional[int] = None


class BlockerTemplate(BaseModel):
    """Ready-to-copy artifact that unblocks OAuth setup or review."""

    title: str
    format: Literal["yaml", "markdown", "text"]
    content: str


class Evidence(BaseModel):
    """One claim, the passage that supports it, and where the passage came from."""

    field: str
    claim: str
    quote: Optional[str] = None
    source_url: Optional[str] = None
    source_kind: Literal["provider_docs", "composio_docs", "probe", "derived"]
    checked_at: str


class Probe(BaseModel):
    """A live HTTP check we ran against the provider's OAuth surface."""

    url: str
    method: Literal["GET", "POST"] = "GET"
    status: Optional[int] = None
    outcome: str
    detail: str
    checked_at: str


class Requirement(BaseModel):
    """Something the developer has to provide or satisfy."""

    name: str
    detail: str
    source_url: Optional[str] = None
    quote: Optional[str] = None


class Gate(BaseModel):
    """An approval or review gate between "works on my machine" and "in production"."""

    name: str
    trigger: str
    wait: Optional[str] = None
    source_url: Optional[str] = None
    quote: Optional[str] = None


class Blocker(BaseModel):
    """A known failure mode and how to get past it."""

    symptom: str
    cause: str
    fix: str


class OAuthGuide(BaseModel):
    """Unified contract shared by verified library guides and live-researched guides."""

    id: str = Field(..., min_length=1, pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str = Field(..., min_length=1)
    category: str = Field(..., min_length=1)
    difficulty: Literal["Easy", "Medium", "Hard", "Unrated"]
    setup_time: str
    setup_hours: float = Field(..., ge=0.0)
    approval_wait: str
    approval_days: int = Field(..., ge=0)
    managed_auth_status: str
    composio_decision: str
    gotcha_2026: str
    agent_can_do: List[str]
    human_must_do: List[str]
    steps: List[str]
    verified_facts: List[str]
    uncertainties: List[str]
    tested_live: bool = False
    sources: List[SourceLink] = Field(..., min_length=1)
    templates: List[BlockerTemplate] = Field(default_factory=list)

    # --- evidence layer -------------------------------------------------
    evidence_level: Literal["probed", "documented", "partial"] = "documented"
    scored: bool = True
    read_status: Literal["read", "unread"] = "read"
    difficulty_score: int = Field(default=2, ge=1, le=5)
    difficulty_reasons: List[str] = Field(default_factory=list)
    evidence: List[Evidence] = Field(default_factory=list)
    probes: List[Probe] = Field(default_factory=list)
    requirements: List[Requirement] = Field(default_factory=list)
    gates: List[Gate] = Field(default_factory=list)
    blockers: List[Blocker] = Field(default_factory=list)
    docs_checked: List[str] = Field(default_factory=list)
    generated_at: Optional[str] = None
    method: str = ""
    share_slug: Optional[str] = None


class InvestigateRequest(BaseModel):
    """Request payload for live OAuth app investigation."""

    query: str = Field(..., min_length=1)
    use_case: Literal["b2b", "internal", "triggers"] = "b2b"

    @field_validator("query")
    @classmethod
    def query_must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("query must not be empty or whitespace")
        return stripped


class ResolveRequest(BaseModel):
    query: str = Field(..., min_length=1)

    @field_validator("query")
    @classmethod
    def not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("query must not be empty or whitespace")
        return stripped


class CollectRequest(BaseModel):
    app: str = Field(..., min_length=1)
    docs_urls: List[str] = Field(default_factory=list)


class ProbeRequest(BaseModel):
    app: str = Field(..., min_length=1)
    docs_urls: List[str] = Field(default_factory=list)
    authorize_url: Optional[str] = None
    issuer: Optional[str] = None


class SynthesizeRequest(BaseModel):
    app: str = Field(..., min_length=1)
    use_case: Literal["b2b", "internal", "triggers"] = "b2b"
    composio: dict = Field(default_factory=dict)
    pages: List[dict] = Field(default_factory=list)
    probes: List[dict] = Field(default_factory=list)
