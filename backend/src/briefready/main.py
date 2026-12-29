from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse

from briefready.api.middleware import SecurityHeadersAndSizeLimitMiddleware
from briefready.api.routes import router as api_router
from briefready.config import get_settings


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    # Never log HTTP request bodies, headers, or query strings via uvicorn/httpx
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def create_app() -> FastAPI:
    settings = get_settings()
    _configure_logging(settings.log_level)

    app = FastAPI(
        title="BriefReady API",
        version="0.1.0",
        docs_url="/api/docs" if settings.app_env != "production" else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if settings.app_env != "production" else None,
    )

    app.add_middleware(SecurityHeadersAndSizeLimitMiddleware, settings=settings)

    @app.exception_handler(HTTPException)
    async def http_exc_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and "code" in exc.detail and "message" in exc.detail:
            payload = {"code": exc.detail["code"], "message": exc.detail["message"]}
        else:
            payload = {"code": "error", "message": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content=payload, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_exc_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Never echo raw user input back in validation errors
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(x) for x in first.get("loc", []))
        msg = first.get("msg", "Invalid request payload.")
        return JSONResponse(
            status_code=422,
            content={"code": "validation_error", "message": f"{loc}: {msg}" if loc else msg},
        )

    @app.exception_handler(Exception)
    async def unhandled_exc_handler(_request: Request, _exc: Exception) -> JSONResponse:
        logging.getLogger("briefready").error("unhandled_server_error")
        return JSONResponse(
            status_code=500,
            content={
                "code": "internal_error",
                "message": "Something went wrong. Please try again in a moment.",
            },
        )

    app.include_router(api_router)

    # Serve built Vite frontend from the same origin when present
    dist_dir = Path(settings.frontend_dist_dir).resolve()
    if dist_dir.is_dir():

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise HTTPException(
                    status_code=404,
                    detail={"code": "not_found", "message": "API endpoint not found."},
                )
            candidate = (dist_dir / full_path).resolve()
            if full_path and candidate.is_file() and dist_dir in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(dist_dir / "index.html")

    return app


app = create_app()
