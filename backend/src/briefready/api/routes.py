from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from sqlalchemy import text

from briefready.adapters.llm import LLMAdapter
from briefready.api.deps import (
    check_origin,
    enforce_rate_limit,
    get_client_ip_hash,
    require_workspace,
    verify_captcha,
)
from briefready.api.schemas import (
    AddManualItemRequest,
    ApprovalSummarySchema,
    ChecklistItemSchema,
    ClientAnswersViewResponse,
    ClientApprovalViewResponse,
    ClientLinkPurposeResponse,
    ConfigResponse,
    CreateAnswerLinkRequest,
    CreateAnswerLinkResponse,
    CreateApprovalLinkResponse,
    CreateChecklistItemRequest,
    CreateProjectRequest,
    CreateQuestionRequest,
    DeleteWorkspaceRequest,
    DraftQuestionsRequest,
    ExcludeClauseRequest,
    HealthResponse,
    LinkUpdatedResponse,
    LockScopeRequest,
    PatchChangeRequest,
    PatchChangeResponse,
    PatchChecklistItemRequest,
    PatchItemRequest,
    PatchLinkRequest,
    PatchQuestionRequest,
    PostMessageRequest,
    ProjectDetailResponse,
    ProjectListResponse,
    PurgeResponse,
    QuestionSchema,
    RecordPastedApprovalRequest,
    RestoreWorkspaceRequest,
    RestoreWorkspaceResponse,
    RotateRecoveryLinkRequest,
    RotateRecoveryLinkResponse,
    ScopeVersionSchema,
    SubmitClientAnswersRequest,
    SubmitClientAnswersResponse,
    SubmitClientApprovalRequest,
    SubmitClientApprovalResponse,
    WorkspaceCreateResponse,
    WorkspaceInfoResponse,
)
from briefready.config import get_settings
from briefready.db.repositories import create_workspace_and_session
from briefready.db.session import db_session, get_session_factory, set_workspace_context
from briefready.security import (
    constant_time_equals,
    derive_csrf_token,
    generate_secret_token,
    hash_secret,
)
from briefready.services.analysis import persist_project_with_analysis, run_analysis_without_tx
from briefready.services.projects import (
    NotFoundError,
    RevisionConflictError,
    add_manual_item,
    apply_item_action,
    create_checklist_item,
    list_projects_paginated,
    load_full_project,
    set_clause_excluded,
    update_checklist_item,
)
from briefready.services.purge import run_retention_purge
from briefready.services.stage3 import (
    IdempotencyConflictError,
    LinkGoneError,
    ValidationDomainError,
    add_custom_question,
    create_answer_link,
    delete_question,
    draft_questions_for_project,
    get_client_answers_view,
    ingest_pasted_reply,
    revoke_link,
    submit_client_answers,
    update_link_expiry,
    update_question,
)
from briefready.services.stage4 import (
    create_approval_link,
    get_client_approval_view,
    lock_scope_version,
    lookup_client_link_purpose,
    record_pasted_approval,
    submit_client_approval,
)
from briefready.services.stage5 import decide_change
from briefready.services.workspace import (
    delete_workspace_permanently,
    forget_current_session,
    restore_workspace_session,
    rotate_recovery_link,
)

router = APIRouter(prefix="/api")


def _active_model_label() -> str:
    s = get_settings()
    if s.ai_mode == "mock":
        return "mock-deterministic-v1"
    if s.ai_mode == "prototype":
        return s.openrouter_model
    return s.paid_llm_model or "unconfigured"


def _set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.session_ttl_days * 86_400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


def _handle_domain_err(exc: Exception) -> HTTPException:
    if isinstance(exc, RevisionConflictError | IdempotencyConflictError):
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "conflict", "message": str(exc)},
        )
    if isinstance(exc, NotFoundError):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": str(exc)},
        )
    if isinstance(exc, LinkGoneError):
        return HTTPException(
            status_code=status.HTTP_410_GONE,
            detail={"code": "link_gone", "message": str(exc)},
        )
    if isinstance(exc, ValidationDomainError):
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "validation_error", "message": str(exc)},
        )
    raise exc


def _extract_bearer_token(request: Request) -> str:
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "missing_link_token", "message": "Client link token missing."},
        )
    token = header.removeprefix("Bearer ").strip()
    if len(token) < 16 or len(token) > 200:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_link_token", "message": "Client link token invalid."},
        )
    return token


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", ai_mode=get_settings().ai_mode)


@router.get("/config", response_model=ConfigResponse)
def public_config() -> ConfigResponse:
    s = get_settings()
    return ConfigResponse(
        ai_mode=s.ai_mode,
        model_id=_active_model_label(),
        turnstile_enabled=s.turnstile_enabled,
        turnstile_site_key=s.turnstile_site_key,
    )


@router.post("/workspace", response_model=WorkspaceCreateResponse)
async def create_workspace(request: Request, response: Response) -> WorkspaceCreateResponse:
    settings = get_settings()
    check_origin(request, settings)
    ip_hash = get_client_ip_hash(request, settings)
    enforce_rate_limit(f"ws_create:{ip_hash}", limit=20, window_seconds=3600)
    await verify_captcha(request, settings)

    workspace_id = uuid.uuid4()
    recovery_key = generate_secret_token()
    session_token = generate_secret_token()
    csrf_token = derive_csrf_token(session_token)

    with db_session() as s:
        expires_at = create_workspace_and_session(
            s,
            workspace_id=workspace_id,
            recovery_hash=hash_secret(recovery_key),
            session_token_hash=hash_secret(session_token),
            csrf_hash=hash_secret(csrf_token),
            session_ttl_days=settings.session_ttl_days,
        )

    _set_session_cookie(response, session_token)
    origin = request.headers.get("origin") or settings.app_origin
    return WorkspaceCreateResponse(
        csrf_token=csrf_token,
        recovery_url=f"{origin.rstrip('/')}/r#{recovery_key}",
        expires_at=expires_at.isoformat(),
    )


@router.get("/workspace", response_model=WorkspaceInfoResponse)
def get_workspace(request: Request) -> WorkspaceInfoResponse:
    auth = require_workspace(request, require_csrf=False)
    enforce_rate_limit(f"read_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    settings = get_settings()
    raw_session_token = request.cookies.get(settings.session_cookie_name, "")
    csrf_token = derive_csrf_token(raw_session_token)
    return WorkspaceInfoResponse(
        csrf_token=csrf_token,
        expires_at=auth.expires_at.isoformat(),
        ai_mode=settings.ai_mode,
        model_id=_active_model_label(),
    )


@router.post("/workspace/restore", response_model=RestoreWorkspaceResponse)
async def restore_workspace(
    request: Request,
    response: Response,
    payload: RestoreWorkspaceRequest,
) -> RestoreWorkspaceResponse:
    settings = get_settings()
    check_origin(request, settings)
    ip_hash = get_client_ip_hash(request, settings)
    enforce_rate_limit(f"ws_restore:{ip_hash}", limit=10, window_seconds=900)
    await verify_captcha(request, settings)

    with db_session() as s:
        restored = restore_workspace_session(
            s,
            recovery_key=payload.key,
            session_ttl_days=settings.session_ttl_days,
        )
    if restored is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "invalid_recovery_key",
                "message": "This recovery link is invalid or has been replaced.",
            },
        )
    _wid, csrf_token, session_token, expires_at = restored
    _set_session_cookie(response, session_token)
    return RestoreWorkspaceResponse(csrf_token=csrf_token, expires_at=expires_at.isoformat())


@router.post("/workspace/recovery-link", response_model=RotateRecoveryLinkResponse)
def replace_recovery_link(
    request: Request,
    payload: RotateRecoveryLinkRequest,
) -> RotateRecoveryLinkResponse:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    settings = get_settings()
    with db_session() as s:
        new_key = rotate_recovery_link(
            s,
            workspace_id=auth.workspace_id,
            current_session_hash=auth.session_token_hash,
            end_other_sessions=payload.end_other_sessions,
        )
    origin = request.headers.get("origin") or settings.app_origin
    return RotateRecoveryLinkResponse(recovery_url=f"{origin.rstrip('/')}/r#{new_key}")


@router.post("/workspace/forget", status_code=status.HTTP_204_NO_CONTENT)
def forget_browser(request: Request, response: Response) -> Response:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    with db_session() as s:
        forget_current_session(
            s,
            workspace_id=auth.workspace_id,
            session_token_hash=auth.session_token_hash,
        )
    _clear_session_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.delete("/workspace", status_code=status.HTTP_204_NO_CONTENT)
def delete_workspace(
    request: Request,
    response: Response,
    _payload: DeleteWorkspaceRequest,
) -> Response:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"delete_ws_m:{auth.workspace_id}", limit=20, window_seconds=60)
    with db_session() as s:
        delete_workspace_permanently(s, workspace_id=auth.workspace_id)
    _clear_session_cookie(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/projects", response_model=ProjectListResponse)
def list_projects(
    request: Request,
    cursor: str | None = Query(default=None, max_length=256),
    limit: int = Query(default=20, ge=1, le=50),
) -> ProjectListResponse:
    auth = require_workspace(request, require_csrf=False)
    enforce_rate_limit(f"read_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    with db_session() as s:
        result = list_projects_paginated(
            s,
            workspace_id=auth.workspace_id,
            cursor=cursor,
            limit=limit,
        )
    return ProjectListResponse.model_validate(result)


@router.post("/projects", response_model=ProjectDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    request: Request,
    payload: CreateProjectRequest,
) -> ProjectDetailResponse:
    auth = require_workspace(request, require_csrf=True)
    settings = get_settings()
    ip_hash = get_client_ip_hash(request, settings)

    enforce_rate_limit(f"analyze_ws_m:{auth.workspace_id}", limit=10, window_seconds=60)
    enforce_rate_limit(f"analyze_ws_d:{auth.workspace_id}", limit=100, window_seconds=86_400)
    enforce_rate_limit(f"analyze_ip_d:{ip_hash}", limit=300, window_seconds=86_400)
    await verify_captcha(request, settings)

    with db_session() as s:
        set_workspace_context(s, auth.workspace_id)
        proj_count = int(s.execute(text("SELECT count(*) FROM projects")).scalar_one())
    if proj_count >= settings.max_projects_per_workspace:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "quota_exceeded",
                "message": (
                    f"Project limit reached ({settings.max_projects_per_workspace} per workspace)."
                ),
            },
        )

    llm_adapter = LLMAdapter(settings)
    try:
        analysis = await run_analysis_without_tx(
            payload.text,
            settings=settings,
            llm_adapter=llm_adapter,
            db_session_factory=get_session_factory(),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "invalid_input", "message": str(exc)},
        ) from exc

    with db_session() as s:
        project_id, _revision = persist_project_with_analysis(
            s,
            workspace_id=auth.workspace_id,
            title=payload.title,
            analysis=analysis,
        )
        full = load_full_project(s, workspace_id=auth.workspace_id, project_id=project_id)
    assert full is not None
    return ProjectDetailResponse.model_validate(full)


@router.get("/projects/{project_id}", response_model=ProjectDetailResponse)
def get_project(project_id: uuid.UUID, request: Request) -> ProjectDetailResponse:
    auth = require_workspace(request, require_csrf=False)
    enforce_rate_limit(f"read_proj_m:{auth.workspace_id}", limit=120, window_seconds=60)
    with db_session() as s:
        detail = load_full_project(s, workspace_id=auth.workspace_id, project_id=project_id)
    if not detail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Project not found."},
        )
    return ProjectDetailResponse.model_validate(detail)


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: uuid.UUID, request: Request) -> Response:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    with db_session() as s:
        set_workspace_context(s, auth.workspace_id)
        deleted_id = s.execute(
            text("DELETE FROM projects WHERE id = :pid RETURNING id"),
            {"pid": project_id},
        ).scalar_one_or_none()
        s.commit()
    if deleted_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Project not found."},
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/items/{item_id}", response_model=ProjectDetailResponse)
def patch_item(
    item_id: uuid.UUID,
    request: Request,
    payload: PatchItemRequest,
) -> ProjectDetailResponse:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    if payload.action == "REWORD" and not payload.text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "validation_error", "message": "Reword action requires text."},
        )
    if payload.action == "MOVE" and not payload.slot:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "validation_error", "message": "Move action requires a slot."},
        )
    try:
        with db_session() as s:
            updated = apply_item_action(
                s,
                workspace_id=auth.workspace_id,
                item_id=item_id,
                action=payload.action,
                expected_revision=payload.revision,
                user_text=payload.text,
                slot=payload.slot,
            )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "validation_error", "message": str(exc)},
        ) from exc
    except (RevisionConflictError, NotFoundError) as exc:
        raise _handle_domain_err(exc) from exc
    return ProjectDetailResponse.model_validate(updated)


@router.post(
    "/projects/{project_id}/items",
    response_model=ProjectDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_manual_item(
    project_id: uuid.UUID,
    request: Request,
    payload: AddManualItemRequest,
) -> ProjectDetailResponse:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    try:
        with db_session() as s:
            updated = add_manual_item(
                s,
                workspace_id=auth.workspace_id,
                project_id=project_id,
                slot=payload.slot,
                user_text=payload.text,
                expected_revision=payload.revision,
            )
    except (RevisionConflictError, NotFoundError) as exc:
        raise _handle_domain_err(exc) from exc
    return ProjectDetailResponse.model_validate(updated)


@router.post(
    "/projects/{project_id}/clauses/{clause_no}/exclude",
    response_model=ProjectDetailResponse,
)
def post_exclude_clause(
    project_id: uuid.UUID,
    clause_no: int,
    request: Request,
    payload: ExcludeClauseRequest,
) -> ProjectDetailResponse:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    if clause_no < 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "invalid_clause", "message": "Clause number must be >= 1."},
        )
    try:
        with db_session() as s:
            updated = set_clause_excluded(
                s,
                workspace_id=auth.workspace_id,
                project_id=project_id,
                clause_no=clause_no,
                excluded=payload.excluded,
                expected_revision=payload.revision,
            )
    except (RevisionConflictError, NotFoundError) as exc:
        raise _handle_domain_err(exc) from exc
    return ProjectDetailResponse.model_validate(updated)


@router.post(
    "/projects/{project_id}/checklist-items",
    response_model=ChecklistItemSchema,
    status_code=status.HTTP_201_CREATED,
)
def post_checklist_item(
    project_id: uuid.UUID,
    request: Request,
    payload: CreateChecklistItemRequest,
) -> ChecklistItemSchema:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    settings = get_settings()
    try:
        with db_session() as s:
            item = create_checklist_item(
                s,
                workspace_id=auth.workspace_id,
                project_id=project_id,
                label=payload.label,
                max_items=settings.max_checklist_per_project,
            )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "quota_exceeded", "message": str(exc)},
        ) from exc
    except NotFoundError as exc:
        raise _handle_domain_err(exc) from exc
    return ChecklistItemSchema.model_validate(item)


@router.patch("/checklist-items/{checklist_id}", response_model=ChecklistItemSchema)
def patch_checklist_item(
    checklist_id: uuid.UUID,
    request: Request,
    payload: PatchChecklistItemRequest,
) -> ChecklistItemSchema:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    try:
        with db_session() as s:
            item = update_checklist_item(
                s,
                workspace_id=auth.workspace_id,
                checklist_id=checklist_id,
                expected_revision=payload.revision,
                ticked=payload.ticked,
                label=payload.label,
                removed=payload.removed,
            )
    except (RevisionConflictError, NotFoundError) as exc:
        raise _handle_domain_err(exc) from exc
    return ChecklistItemSchema.model_validate(item)


@router.post("/projects/{project_id}/questions/draft", response_model=list[QuestionSchema])
async def draft_questions(
    project_id: uuid.UUID,
    request: Request,
    payload: DraftQuestionsRequest,
) -> list[QuestionSchema]:
    auth = require_workspace(request, require_csrf=True)
    settings = get_settings()
    ip_hash = get_client_ip_hash(request, settings)
    enforce_rate_limit(f"analyze_ws_m:{auth.workspace_id}", limit=10, window_seconds=60)
    enforce_rate_limit(f"analyze_ws_d:{auth.workspace_id}", limit=100, window_seconds=86_400)
    enforce_rate_limit(f"analyze_ip_d:{ip_hash}", limit=300, window_seconds=86_400)
    await verify_captcha(request, settings)

    try:
        rows = await draft_questions_for_project(
            session_factory=get_session_factory(),
            workspace_id=auth.workspace_id,
            project_id=project_id,
            expected_revision=payload.revision,
            settings=settings,
            llm_adapter=LLMAdapter(settings),
        )
    except (RevisionConflictError, NotFoundError) as exc:
        raise _handle_domain_err(exc) from exc
    return [QuestionSchema.model_validate(r) for r in rows]


@router.post(
    "/projects/{project_id}/questions",
    response_model=QuestionSchema,
    status_code=status.HTTP_201_CREATED,
)
def post_custom_question(
    project_id: uuid.UUID,
    request: Request,
    payload: CreateQuestionRequest,
) -> QuestionSchema:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    settings = get_settings()
    try:
        with db_session() as s:
            q = add_custom_question(
                s,
                workspace_id=auth.workspace_id,
                project_id=project_id,
                slot=payload.slot,
                body=payload.text,
                raw_options=[o.model_dump() for o in payload.options],
                max_questions=settings.max_questions_per_project,
            )
    except (NotFoundError, ValidationDomainError) as exc:
        raise _handle_domain_err(exc) from exc
    return QuestionSchema.model_validate(q)


@router.patch("/questions/{question_id}", response_model=QuestionSchema)
def patch_question(
    question_id: uuid.UUID,
    request: Request,
    payload: PatchQuestionRequest,
) -> QuestionSchema:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    raw_opts: list[dict[str, object]] | None = (
        [o.model_dump() for o in payload.options] if payload.options is not None else None
    )
    try:
        with db_session() as s:
            q = update_question(
                s,
                workspace_id=auth.workspace_id,
                question_id=question_id,
                expected_revision=payload.revision,
                body=payload.text,
                raw_options=raw_opts,
                approved=payload.approved,
            )
    except (RevisionConflictError, NotFoundError, ValidationDomainError) as exc:
        raise _handle_domain_err(exc) from exc
    return QuestionSchema.model_validate(q)


@router.delete("/questions/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_question(question_id: uuid.UUID, request: Request) -> Response:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    try:
        with db_session() as s:
            delete_question(s, workspace_id=auth.workspace_id, question_id=question_id)
    except NotFoundError as exc:
        raise _handle_domain_err(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/projects/{project_id}/answer-links",
    response_model=CreateAnswerLinkResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_answer_link(
    project_id: uuid.UUID,
    request: Request,
    payload: CreateAnswerLinkRequest,
) -> CreateAnswerLinkResponse:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    settings = get_settings()
    origin = request.headers.get("origin") or settings.app_origin
    qids: list[uuid.UUID] | None = None
    if payload.question_ids:
        try:
            qids = [uuid.UUID(q) for q in payload.question_ids]
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={"code": "validation_error", "message": "Invalid question ID format."},
            ) from exc
    try:
        with db_session() as s:
            created = create_answer_link(
                s,
                workspace_id=auth.workspace_id,
                project_id=project_id,
                question_ids=qids,
                origin=origin,
            )
    except (NotFoundError, ValidationDomainError) as exc:
        raise _handle_domain_err(exc) from exc
    return CreateAnswerLinkResponse.model_validate(created)


@router.patch("/links/{link_id}", response_model=LinkUpdatedResponse)
def patch_link(
    link_id: uuid.UUID,
    request: Request,
    payload: PatchLinkRequest,
) -> LinkUpdatedResponse:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    try:
        exp = datetime.fromisoformat(payload.expires_at)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "invalid_date", "message": "Invalid expiry timestamp."},
        ) from exc
    try:
        with db_session() as s:
            updated = update_link_expiry(
                s, workspace_id=auth.workspace_id, link_id=link_id, expires_at=exp
            )
    except (NotFoundError, ValidationDomainError) as exc:
        raise _handle_domain_err(exc) from exc
    return LinkUpdatedResponse.model_validate(updated)


@router.delete("/links/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_link(link_id: uuid.UUID, request: Request) -> Response:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    try:
        with db_session() as s:
            revoke_link(s, workspace_id=auth.workspace_id, link_id=link_id)
    except NotFoundError as exc:
        raise _handle_domain_err(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/projects/{project_id}/messages", response_model=ProjectDetailResponse)
async def post_project_message(
    project_id: uuid.UUID,
    request: Request,
    payload: PostMessageRequest,
) -> ProjectDetailResponse:
    auth = require_workspace(request, require_csrf=True)
    settings = get_settings()
    ip_hash = get_client_ip_hash(request, settings)
    enforce_rate_limit(f"analyze_ws_m:{auth.workspace_id}", limit=10, window_seconds=60)
    enforce_rate_limit(f"analyze_ws_d:{auth.workspace_id}", limit=100, window_seconds=86_400)
    enforce_rate_limit(f"analyze_ip_d:{ip_hash}", limit=300, window_seconds=86_400)
    await verify_captcha(request, settings)

    try:
        full = await ingest_pasted_reply(
            session_factory=get_session_factory(),
            workspace_id=auth.workspace_id,
            project_id=project_id,
            raw_text=payload.text,
            expected_revision=payload.revision,
            settings=settings,
            llm_adapter=LLMAdapter(settings),
            kind=payload.kind,
        )
    except (RevisionConflictError, NotFoundError, ValidationDomainError) as exc:
        raise _handle_domain_err(exc) from exc
    return ProjectDetailResponse.model_validate(full)


@router.get("/client/answers", response_model=ClientAnswersViewResponse)
def client_get_answers(request: Request) -> ClientAnswersViewResponse:
    settings = get_settings()
    ip_hash = get_client_ip_hash(request, settings)
    enforce_rate_limit(f"client_view:{ip_hash}", limit=30, window_seconds=60)
    raw_token = _extract_bearer_token(request)
    try:
        with db_session() as s:
            view = get_client_answers_view(s, raw_token=raw_token)
    except LinkGoneError as exc:
        raise _handle_domain_err(exc) from exc
    return ClientAnswersViewResponse.model_validate(view)


@router.post("/client/answers", response_model=SubmitClientAnswersResponse)
def client_submit_answers(
    request: Request,
    payload: SubmitClientAnswersRequest,
) -> SubmitClientAnswersResponse:
    settings = get_settings()
    ip_hash = get_client_ip_hash(request, settings)
    enforce_rate_limit(f"client_submit:{ip_hash}", limit=5, window_seconds=60)
    raw_token = _extract_bearer_token(request)
    idem_key = request.headers.get("idempotency-key", "").strip()
    if not idem_key or len(idem_key) > 128:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "missing_idempotency_key",
                "message": "Idempotency-Key header is required.",
            },
        )
    submitted: list[dict[str, Any]] = [a.model_dump() for a in payload.answers]
    try:
        with db_session() as s:
            receipt = submit_client_answers(
                s,
                raw_token=raw_token,
                idempotency_key=idem_key,
                submitted_answers=submitted,
            )
    except (LinkGoneError, IdempotencyConflictError, ValidationDomainError) as exc:
        raise _handle_domain_err(exc) from exc
    return SubmitClientAnswersResponse.model_validate(receipt)


@router.post(
    "/projects/{project_id}/scope-versions",
    response_model=ScopeVersionSchema,
    status_code=status.HTTP_201_CREATED,
)
def post_scope_version(
    project_id: uuid.UUID,
    request: Request,
    payload: LockScopeRequest,
) -> ScopeVersionSchema:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    settings = get_settings()
    try:
        with db_session() as s:
            sv = lock_scope_version(
                s,
                workspace_id=auth.workspace_id,
                project_id=project_id,
                expected_revision=payload.revision,
                max_versions=settings.max_scope_versions_per_project,
            )
    except (RevisionConflictError, NotFoundError, ValidationDomainError) as exc:
        raise _handle_domain_err(exc) from exc
    return ScopeVersionSchema.model_validate(sv)


@router.post(
    "/scope-versions/{version_id}/approval-links",
    response_model=CreateApprovalLinkResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_approval_link(
    version_id: uuid.UUID,
    request: Request,
) -> CreateApprovalLinkResponse:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    settings = get_settings()
    origin = request.headers.get("origin") or settings.app_origin
    try:
        with db_session() as s:
            created = create_approval_link(
                s,
                workspace_id=auth.workspace_id,
                version_id=version_id,
                origin=origin,
            )
    except NotFoundError as exc:
        raise _handle_domain_err(exc) from exc
    return CreateApprovalLinkResponse.model_validate(created)


@router.post(
    "/scope-versions/{version_id}/approvals",
    response_model=ApprovalSummarySchema,
    status_code=status.HTTP_201_CREATED,
)
def post_pasted_approval(
    version_id: uuid.UUID,
    request: Request,
    payload: RecordPastedApprovalRequest,
) -> ApprovalSummarySchema:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    try:
        with db_session() as s:
            ap = record_pasted_approval(
                s,
                workspace_id=auth.workspace_id,
                version_id=version_id,
                reply_text=payload.reply_text,
                decision=payload.decision,
            )
    except (NotFoundError, ValidationDomainError) as exc:
        raise _handle_domain_err(exc) from exc
    return ApprovalSummarySchema.model_validate(ap)


@router.patch("/changes/{change_id}", response_model=PatchChangeResponse)
def patch_change(
    change_id: uuid.UUID,
    request: Request,
    payload: PatchChangeRequest,
) -> PatchChangeResponse:
    auth = require_workspace(request, require_csrf=True)
    enforce_rate_limit(f"write_ws_m:{auth.workspace_id}", limit=60, window_seconds=60)
    try:
        with db_session() as s:
            result = decide_change(
                s,
                workspace_id=auth.workspace_id,
                change_id=change_id,
                decision=payload.decision,
                outcome=payload.outcome,
                locked_item_id=payload.locked_item_id,
                expected_revision=payload.revision,
            )
    except (RevisionConflictError, NotFoundError, ValidationDomainError) as exc:
        raise _handle_domain_err(exc) from exc
    return PatchChangeResponse.model_validate(result)


@router.get("/client/link", response_model=ClientLinkPurposeResponse)
def client_get_link_purpose(request: Request) -> ClientLinkPurposeResponse:
    settings = get_settings()
    ip_hash = get_client_ip_hash(request, settings)
    enforce_rate_limit(f"client_view:{ip_hash}", limit=30, window_seconds=60)
    raw_token = _extract_bearer_token(request)
    try:
        with db_session() as s:
            purpose = lookup_client_link_purpose(s, raw_token=raw_token)
    except LinkGoneError as exc:
        raise _handle_domain_err(exc) from exc
    return ClientLinkPurposeResponse.model_validate({"purpose": purpose})


@router.get("/client/approval", response_model=ClientApprovalViewResponse)
def client_get_approval(request: Request) -> ClientApprovalViewResponse:
    settings = get_settings()
    ip_hash = get_client_ip_hash(request, settings)
    enforce_rate_limit(f"client_view:{ip_hash}", limit=30, window_seconds=60)
    raw_token = _extract_bearer_token(request)
    try:
        with db_session() as s:
            view = get_client_approval_view(s, raw_token=raw_token)
    except LinkGoneError as exc:
        raise _handle_domain_err(exc) from exc
    return ClientApprovalViewResponse.model_validate(view)


@router.post("/client/approval", response_model=SubmitClientApprovalResponse)
def client_submit_approval(
    request: Request,
    payload: SubmitClientApprovalRequest,
) -> SubmitClientApprovalResponse:
    settings = get_settings()
    ip_hash = get_client_ip_hash(request, settings)
    enforce_rate_limit(f"client_submit:{ip_hash}", limit=5, window_seconds=60)
    raw_token = _extract_bearer_token(request)
    idem_key = request.headers.get("idempotency-key", "").strip()
    if not idem_key or len(idem_key) > 128:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "missing_idempotency_key",
                "message": "Idempotency-Key header is required.",
            },
        )
    try:
        with db_session() as s:
            result = submit_client_approval(
                s,
                raw_token=raw_token,
                idempotency_key=idem_key,
                decision=payload.decision,
                comment=payload.comment,
            )
    except (LinkGoneError, IdempotencyConflictError, ValidationDomainError) as exc:
        raise _handle_domain_err(exc) from exc
    return SubmitClientApprovalResponse.model_validate(result)


@router.post("/internal/purge", response_model=PurgeResponse)
def trigger_purge(request: Request) -> PurgeResponse:
    settings = get_settings()
    provided = request.headers.get("x-purge-secret", "")
    auth_header = request.headers.get("authorization", "")
    if not provided and auth_header.startswith("Bearer "):
        provided = auth_header.removeprefix("Bearer ").strip()
    valid_secrets = [sec for sec in (settings.purge_cron_secret, settings.cron_secret) if sec]
    if (
        not valid_secrets
        or not provided
        or not any(constant_time_equals(provided, sec) for sec in valid_secrets)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "forbidden", "message": "Invalid purge credentials."},
        )
    return PurgeResponse(result=run_retention_purge(settings))
