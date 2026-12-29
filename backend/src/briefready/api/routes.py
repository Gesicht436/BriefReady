from __future__ import annotations

import uuid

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
    ConfigResponse,
    CreateProjectRequest,
    CreateProjectResponse,
    HealthResponse,
    ProjectDetailResponse,
    ProjectListResponse,
    ProjectSummary,
    PurgeResponse,
    WorkspaceCreateResponse,
    WorkspaceInfoResponse,
)
from briefready.config import get_settings
from briefready.db.repositories import create_workspace_and_session
from briefready.db.session import db_session, get_session_factory, set_workspace_context
from briefready.security import constant_time_equals, generate_secret_token, hash_secret
from briefready.services.analysis import (
    load_project_detail,
    persist_project_with_analysis,
    run_analysis_without_tx,
)
from briefready.services.purge import run_retention_purge

router = APIRouter(prefix="/api")


def _active_model_label() -> str:
    s = get_settings()
    if s.ai_mode == "mock":
        return "mock-deterministic-v1"
    if s.ai_mode == "prototype":
        return s.openrouter_model
    return s.paid_llm_model or "unconfigured"


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", ai_mode=get_settings().ai_mode)


@router.get("/config", response_model=ConfigResponse)
def public_config() -> ConfigResponse:
    s = get_settings()
    return ConfigResponse(
        ai_mode=s.ai_mode,
        model_id=_active_model_label(),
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
    csrf_token = generate_secret_token()

    with db_session() as s:
        expires_at = create_workspace_and_session(
            s,
            workspace_id=workspace_id,
            recovery_hash=hash_secret(recovery_key),
            session_token_hash=hash_secret(session_token),
            csrf_hash=hash_secret(csrf_token),
            session_ttl_days=settings.session_ttl_days,
        )

    response.set_cookie(
        key=settings.session_cookie_name,
        value=session_token,
        max_age=settings.session_ttl_days * 86_400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    origin = request.headers.get("origin") or settings.app_origin
    recovery_url = f"{origin.rstrip('/')}/r#{recovery_key}"
    return WorkspaceCreateResponse(
        csrf_token=csrf_token,
        recovery_url=recovery_url,
        expires_at=expires_at.isoformat(),
    )


@router.get("/workspace", response_model=WorkspaceInfoResponse)
def get_workspace(request: Request) -> WorkspaceInfoResponse:
    auth = require_workspace(request, require_csrf=False)
    settings = get_settings()
    # For Stage 1 reloads, rotate CSRF token atomically on GET if client lost in-memory copy.
    new_csrf = generate_secret_token()
    with db_session() as s:
        set_workspace_context(s, auth.workspace_id)
        s.execute(
            text("UPDATE sessions SET csrf_hash = :ch WHERE token_hash = :th"),
            {"ch": hash_secret(new_csrf), "th": auth.session_token_hash},
        )
        s.commit()
    return WorkspaceInfoResponse(
        csrf_token=new_csrf,
        expires_at=auth.expires_at.isoformat(),
        ai_mode=settings.ai_mode,
        model_id=_active_model_label(),
    )


@router.get("/projects", response_model=ProjectListResponse)
def list_projects(
    request: Request,
    limit: int = Query(default=20, ge=1, le=50),
) -> ProjectListResponse:
    auth = require_workspace(request, require_csrf=False)
    with db_session() as s:
        set_workspace_context(s, auth.workspace_id)
        rows = list(
            s.execute(
                text(
                    """
                    SELECT id, title, updated_at
                    FROM projects
                    ORDER BY updated_at DESC, id DESC
                    LIMIT :lim
                    """
                ),
                {"lim": limit},
            ).mappings()
        )
    return ProjectListResponse(
        projects=[
            ProjectSummary(
                id=str(r["id"]),
                title=str(r["title"]),
                state="draft",
                updated_at=r["updated_at"].isoformat(),
            )
            for r in rows
        ],
        next_cursor=None,
    )


@router.post("/projects", response_model=CreateProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    request: Request,
    payload: CreateProjectRequest,
) -> CreateProjectResponse:
    auth = require_workspace(request, require_csrf=True)
    settings = get_settings()
    ip_hash = get_client_ip_hash(request, settings)

    enforce_rate_limit(f"analyze_ws_m:{auth.workspace_id}", limit=10, window_seconds=60)
    enforce_rate_limit(f"analyze_ws_d:{auth.workspace_id}", limit=100, window_seconds=86_400)
    enforce_rate_limit(f"analyze_ip_d:{ip_hash}", limit=300, window_seconds=86_400)
    await verify_captcha(request, settings)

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
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "invalid_input", "message": str(exc)},
        ) from exc

    with db_session() as s:
        project_id, revision = persist_project_with_analysis(
            s,
            workspace_id=auth.workspace_id,
            title=payload.title,
            analysis=analysis,
        )

    return CreateProjectResponse.model_validate(
        {
            "id": str(project_id),
            "title": payload.title,
            "revision": revision,
            "analysis": analysis,
        }
    )


@router.get("/projects/{project_id}", response_model=ProjectDetailResponse)
def get_project(project_id: uuid.UUID, request: Request) -> ProjectDetailResponse:
    auth = require_workspace(request, require_csrf=False)
    with db_session() as s:
        detail = load_project_detail(s, workspace_id=auth.workspace_id, project_id=project_id)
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


@router.post("/internal/purge", response_model=PurgeResponse)
def trigger_purge(request: Request) -> PurgeResponse:
    settings = get_settings()
    provided = request.headers.get("x-purge-secret", "")
    auth_header = request.headers.get("authorization", "")
    if not provided and auth_header.startswith("Bearer "):
        provided = auth_header.removeprefix("Bearer ").strip()
    if not provided or not constant_time_equals(provided, settings.purge_cron_secret):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "forbidden", "message": "Invalid purge credentials."},
        )
    return PurgeResponse(result=run_retention_purge(settings))
