from __future__ import annotations

from typing import Any, Literal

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
    excluded: bool = False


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
    rejected: bool = False
    reworded_text: str | None = None
    clause_excluded: bool = False


class AddedItemSchema(StrictModel):
    id: str
    slot: str
    text: str
    created_at: str


class ChecklistItemSchema(StrictModel):
    id: str
    item_id: str | None = None
    label: str
    source: Literal["CONFIRMED", "ADDED_BY_US"]
    ticked: bool
    removed: bool
    revision: int


class AnalysisSchema(StrictModel):
    source_text: str
    mode: str
    model_id: str
    rule_version: str
    clauses: list[ClauseSchema]
    items: list[ItemSchema]
    added_items: list[AddedItemSchema] = Field(default_factory=list)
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


class RestoreWorkspaceRequest(StrictModel):
    key: str = Field(min_length=16, max_length=200)

    @field_validator("key")
    @classmethod
    def clean_key(cls, v: str) -> str:
        cleaned = normalize_text(v).strip()
        if len(cleaned) < 16:
            raise ValueError("Recovery key is invalid.")
        return cleaned


class RestoreWorkspaceResponse(StrictModel):
    csrf_token: str
    expires_at: str


class RotateRecoveryLinkRequest(StrictModel):
    end_other_sessions: bool = False


class RotateRecoveryLinkResponse(StrictModel):
    recovery_url: str


class DeleteWorkspaceRequest(StrictModel):
    confirm: Literal[True]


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
    checklist_items: list[ChecklistItemSchema] = Field(default_factory=list)


class ProjectSummary(StrictModel):
    id: str
    title: str
    state: str
    updated_at: str
    expires_at: str | None = None
    has_new_answers: bool = False


class ProjectListResponse(StrictModel):
    projects: list[ProjectSummary]
    next_cursor: str | None = None


class QuestionOptionSchema(StrictModel):
    id: str = Field(default="")
    label: str = Field(min_length=1, max_length=140)
    concrete: bool = True
    visual_key: str | None = None

    @field_validator("label")
    @classmethod
    def clean_label(cls, v: str) -> str:
        cleaned = normalize_text(v).strip()
        if not cleaned:
            raise ValueError("Option label cannot be empty.")
        return cleaned


class QuestionSchema(StrictModel):
    id: str
    slot: str
    text: str
    rank: int
    options: list[QuestionOptionSchema]
    approved: bool
    revision: int


class LinkSummarySchema(StrictModel):
    id: str
    purpose: str
    expires_at: str
    revoked_at: str | None = None
    consumed_at: str | None = None
    receipt_id: str | None = None
    created_at: str


class MessageSummarySchema(StrictModel):
    id: str
    kind: str
    body: str
    created_at: str


class ApprovalSummarySchema(StrictModel):
    id: str
    method: Literal["LINK", "PASTED_REPLY"]
    decision: Literal["APPROVED", "CHANGES_REQUESTED"]
    comment: str | None = None
    created_at: str


class OpenApprovalLinkSchema(StrictModel):
    id: str
    expires_at: str


class ScopeVersionSchema(StrictModel):
    id: str
    sequence: int
    content: dict[str, Any]
    created_at: str
    approvals: list[ApprovalSummarySchema] = Field(default_factory=list)
    open_approval_link: OpenApprovalLinkSchema | None = None


class LockScopeRequest(StrictModel):
    revision: int = Field(ge=1)


class CreateApprovalLinkResponse(StrictModel):
    id: str
    url: str
    expires_at: str


class RecordPastedApprovalRequest(StrictModel):
    reply_text: str = Field(min_length=1, max_length=10_000)
    decision: Literal["APPROVED", "CHANGES_REQUESTED"]

    @field_validator("reply_text")
    @classmethod
    def clean_reply_text(cls, v: str) -> str:
        cleaned = normalize_text(v).strip()
        if not cleaned:
            raise ValueError("Reply text cannot be empty.")
        if len(cleaned) > 10_000:
            raise ValueError("Reply text exceeds 10,000 characters.")
        return cleaned


class ClientLinkPurposeResponse(StrictModel):
    purpose: Literal["ANSWER", "APPROVE_SCOPE"]


class ClientApprovalViewResponse(StrictModel):
    project_title: str
    sequence: int
    content: dict[str, Any]
    expires_at: str
    notice: str


class SubmitClientApprovalRequest(StrictModel):
    decision: Literal["APPROVED", "CHANGES_REQUESTED"]
    comment: str | None = Field(default=None, max_length=2000)

    @field_validator("comment")
    @classmethod
    def clean_comment(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_text(v).strip()
        return cleaned or None


class SubmitClientApprovalResponse(StrictModel):
    decided_at: str
    decision: Literal["APPROVED", "CHANGES_REQUESTED"]
    comment: str | None = None


class LockedCandidateSchema(StrictModel):
    id: str
    slot: str
    polarity: Literal["INCLUDE", "EXCLUDE"]
    quote: str


class ChangeReceiptSchema(StrictModel):
    id: str
    base_version_id: str
    base_version_sequence: int
    item_id: str
    locked_item_id: str | None = None
    old_quote: str | None = None
    new_quote: str
    slot: str
    polarity: Literal["INCLUDE", "EXCLUDE"]
    status: Literal["CONFIRMED", "UNCLEAR"]
    source: str
    outcome: Literal["REPEAT", "CHANGED", "REMOVES", "NEW", "REVIEW"]
    decision: Literal["PENDING", "ACCEPTED", "REJECTED"]
    revision: int
    created_at: str
    locked_candidates: list[LockedCandidateSchema] = Field(default_factory=list)


class PatchChangeRequest(StrictModel):
    decision: Literal["ACCEPTED", "REJECTED"]
    outcome: Literal["REPEAT", "CHANGED", "REMOVES", "NEW", "REVIEW"] | None = None
    locked_item_id: str | None = None
    revision: int = Field(ge=1)


class PatchChangeResponse(StrictModel):
    change: ChangeReceiptSchema
    new_version_id: str | None = None


class ProjectDetailResponse(StrictModel):
    id: str
    title: str
    revision: int
    updated_at: str
    state: str
    analysis: AnalysisSchema
    checklist_items: list[ChecklistItemSchema] = Field(default_factory=list)
    questions: list[QuestionSchema] = Field(default_factory=list)
    links: list[LinkSummarySchema] = Field(default_factory=list)
    messages: list[MessageSummarySchema] = Field(default_factory=list)
    scope_versions: list[ScopeVersionSchema] = Field(default_factory=list)
    changes: list[ChangeReceiptSchema] = Field(default_factory=list)


class DraftQuestionsRequest(StrictModel):
    revision: int = Field(ge=1)


class CreateQuestionRequest(StrictModel):
    slot: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=400)
    options: list[QuestionOptionSchema] = Field(min_length=2, max_length=4)

    @field_validator("text")
    @classmethod
    def clean_text(cls, v: str) -> str:
        cleaned = normalize_text(v).strip()
        if not cleaned:
            raise ValueError("Question text cannot be empty.")
        return cleaned


class PatchQuestionRequest(StrictModel):
    text: str | None = Field(default=None, min_length=1, max_length=400)
    options: list[QuestionOptionSchema] | None = Field(default=None, min_length=2, max_length=4)
    approved: bool | None = None
    revision: int = Field(ge=1)

    @field_validator("text")
    @classmethod
    def clean_optional_text(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_text(v).strip()
        if not cleaned:
            raise ValueError("Question text cannot be empty.")
        return cleaned


class CreateAnswerLinkRequest(StrictModel):
    question_ids: list[str] | None = Field(default=None, max_length=50)


class CreateAnswerLinkResponse(StrictModel):
    id: str
    url: str
    expires_at: str
    question_count: int


class PatchLinkRequest(StrictModel):
    expires_at: str


class LinkUpdatedResponse(StrictModel):
    id: str
    purpose: str
    expires_at: str
    revoked_at: str | None = None
    consumed_at: str | None = None


class ClientQuestionSchema(StrictModel):
    id: str
    slot: str
    text: str
    rank: int
    options: list[QuestionOptionSchema]


class ClientAnswersViewResponse(StrictModel):
    project_title: str
    expires_at: str
    questions: list[ClientQuestionSchema]
    notice: str


class ClientAnswerInput(StrictModel):
    question_id: str
    kind: Literal["OPTION", "TEXT", "NOT_SURE"]
    option_id: str | None = None
    text: str | None = Field(default=None, max_length=500)

    @field_validator("text")
    @classmethod
    def clean_answer_text(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return normalize_text(v).strip()


class SubmitClientAnswersRequest(StrictModel):
    answers: list[ClientAnswerInput] = Field(min_length=1, max_length=50)


class ReceiptAnswerItem(StrictModel):
    question_id: str
    question: str
    kind: str
    answer: str


class SubmitClientAnswersResponse(StrictModel):
    receipt_id: str
    submitted_at: str
    project_title: str
    answers: list[ReceiptAnswerItem]


class PostMessageRequest(StrictModel):
    kind: Literal["REPLY", "FOLLOWUP"]
    text: str = Field(min_length=1, max_length=10_000)
    revision: int = Field(ge=1)

    @field_validator("text")
    @classmethod
    def clean_message_text(cls, v: str) -> str:
        cleaned = normalize_text(v).strip()
        if not cleaned:
            raise ValueError("Message text cannot be empty.")
        if len(cleaned) > 10_000:
            raise ValueError("Message exceeds 10,000 characters.")
        return cleaned


class PatchItemRequest(StrictModel):
    action: Literal["REWORD", "REJECT", "RESTORE", "MOVE", "SELECT_CURRENT"]
    text: str | None = Field(default=None, max_length=1000)
    slot: str | None = Field(default=None, max_length=64)
    revision: int = Field(ge=1)

    @field_validator("text")
    @classmethod
    def clean_optional_text(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_text(v).strip()
        if not cleaned:
            raise ValueError("Text cannot be empty.")
        return cleaned


class AddManualItemRequest(StrictModel):
    slot: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=1000)
    revision: int = Field(ge=1)

    @field_validator("text")
    @classmethod
    def clean_text(cls, v: str) -> str:
        cleaned = normalize_text(v).strip()
        if not cleaned:
            raise ValueError("Item text cannot be empty.")
        return cleaned


class ExcludeClauseRequest(StrictModel):
    excluded: bool
    revision: int = Field(ge=1)


class CreateChecklistItemRequest(StrictModel):
    label: str = Field(min_length=1, max_length=500)

    @field_validator("label")
    @classmethod
    def clean_label(cls, v: str) -> str:
        cleaned = normalize_text(v).strip()
        if not cleaned:
            raise ValueError("Checklist label cannot be empty.")
        return cleaned


class PatchChecklistItemRequest(StrictModel):
    ticked: bool | None = None
    label: str | None = Field(default=None, min_length=1, max_length=500)
    removed: bool | None = None
    revision: int = Field(ge=1)

    @field_validator("label")
    @classmethod
    def clean_optional_label(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_text(v).strip()
        if not cleaned:
            raise ValueError("Checklist label cannot be empty.")
        return cleaned


class HealthResponse(StrictModel):
    status: str
    ai_mode: str


class ConfigResponse(StrictModel):
    ai_mode: str
    model_id: str
    turnstile_enabled: bool = True
    turnstile_site_key: str
    max_input_chars: int = 10_000


class PurgeResponse(StrictModel):
    result: dict[str, Any]
