from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from briefready.domain.normalizer import normalize_text


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorResponse(StrictModel):
    code: str
    message: str


class ClauseSchema(StrictModel):
    id: int
    start: int
    end: int
    coverage: str
    is_quoted_reply: bool = False


class ItemSchema(StrictModel):
    id: str
    clause_id: int
    slot: str
    polarity: str
    quote: str
    start: int
    end: int
    status: str
    reason: str | None
    source: str


class AnalysisSchema(StrictModel):
    source_text: str
    mode: str
    model_id: str
    rule_version: str
    clauses: list[ClauseSchema]
    items: list[ItemSchema]
    missing: list[str]
    files_mentioned: list[str]


class WorkspaceCreateResponse(StrictModel):
    csrf_token: str
    recovery_url: str
    expires_at: str


class WorkspaceInfoResponse(StrictModel):
    csrf_token: str
    expires_at: str
    ai_mode: str
    model_id: str


class CreateProjectRequest(StrictModel):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=10_000)

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str) -> str:
        cleaned = normalize_text(v).strip()
        if not cleaned:
            raise ValueError("Project title cannot be empty.")
        return cleaned

    @field_validator("text")
    @classmethod
    def clean_text(cls, v: str) -> str:
        cleaned = normalize_text(v)
        if not cleaned.strip():
            raise ValueError("Client message text cannot be empty.")
        if len(cleaned) > 10_000:
            raise ValueError("Message exceeds 10,000 characters.")
        return cleaned


class CreateProjectResponse(StrictModel):
    id: str
    title: str
    revision: int
    analysis: AnalysisSchema


class ProjectSummary(StrictModel):
    id: str
    title: str
    state: str
    updated_at: str


class ProjectListResponse(StrictModel):
    projects: list[ProjectSummary]
    next_cursor: str | None = None


class ProjectDetailResponse(StrictModel):
    id: str
    title: str
    revision: int
    updated_at: str
    state: str
    analysis: AnalysisSchema


class HealthResponse(StrictModel):
    status: str
    ai_mode: str


class ConfigResponse(StrictModel):
    ai_mode: str
    model_id: str
    turnstile_site_key: str
    max_input_chars: int = 10_000


class PurgeResponse(StrictModel):
    result: dict[str, Any]
