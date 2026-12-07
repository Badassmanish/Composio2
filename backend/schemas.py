"""Strict Pydantic v2 data contracts for Composio OAuth Compass."""

from __future__ import annotations

from typing import List, Literal

from pydantic import BaseModel, Field, HttpUrl, field_validator


class SourceLink(BaseModel):
    """Official documentation reference link."""

    title: str
    url: HttpUrl


class BlockerTemplate(BaseModel):
    """Ready-to-copy artifact that unblocks OAuth setup or review."""

    title: str
    format: Literal["yaml", "markdown", "text"]
    content: str


class OAuthGuide(BaseModel):
    """Unified contract shared by verified guides and live-researched guides."""

    id: str = Field(..., min_length=1, pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str = Field(..., min_length=1)
    category: str = Field(..., min_length=1)
    difficulty: Literal["Easy", "Medium", "Hard"]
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
