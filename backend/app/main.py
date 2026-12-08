"""FastAPI application factory.

Phase 2 surface: /health (liveness), /ready (dependency readiness),
/api/auth/login, /api/auth/me. Chat and admin surfaces arrive in later phases.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.admin import router as admin_router
from app.api.onboarding import router as company_router
from app.api.table_intelligence import router as table_intelligence_router
from app.api.benchmark import router as benchmark_router
from app.api.analysis import router as analysis_router
from app.api.chat import router as chat_router
from app.api.documents import router as documents_router
from app.api.query import router as query_router
from app.auth.deps import CurrentUser, get_current_user
from app.auth.router import router as auth_router
from app.core.cache import redis_health
from app.company.registry import get_company_profile
from app.company.binding import validate_deployment_binding
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging, get_logger
from app.core.vector import qdrant_health
from app.database.business import business_db_health
from app.database.session import get_session_factory
from app.llm.gateway import OpenRouterGateway

log = get_logger("app")


def _app_db_health() -> dict:
    try:
        factory = get_session_factory()
        with factory() as session:
            session.execute(text("SELECT 1"))
        return {"status": "up"}
    except Exception as exc:  # noqa: BLE001
        return {"status": "down", "error": type(exc).__name__}


def create_app() -> FastAPI:
    configure_logging()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        # Reject a mismatched catalog/database configuration before requests.
        validate_deployment_binding(get_settings(), get_company_profile())
        if get_company_profile().runtime == "generic_pilot":
            from app.company.pilot_live import verify_pilot_live
            verify_pilot_live()
        # Initialise the LangGraph checkpointer at startup, NOT lazily inside
        # the first chat request: PostgresSaver.setup() runs CREATE INDEX
        # CONCURRENTLY, which waits for every already-open transaction —
        # including the in-flight chat request's own DB session — and so
        # deadlocks the first chat turn on a fresh app DB (observed
        # 2026-12-01 retest: first turn stuck >15 min). At startup no
        # request transaction exists, so setup completes immediately.
        # Guarded: if the app DB is down at startup, log and continue; the
        # lazy init in get_checkpointer() retries on first chat.
        try:
            from app.workflows.memory import get_checkpointer

            get_checkpointer()
            log.info("checkpointer initialised at startup")
        except Exception as exc:  # noqa: BLE001
            if get_company_profile().runtime == "generic_pilot":
                raise RuntimeError("Pilot checkpointer initialization failed") from None
            log.warning(
                "checkpointer startup init failed (%s); lazy init will retry "
                "on first chat",
                type(exc).__name__,
            )
        try:
            yield
        finally:
            from app.llm.runtime import runtime
            runtime.close()
            from app.database.business import close_business_pools
            close_business_pools()
            from app.core.cache import close_redis_clients
            close_redis_clients()

    app = FastAPI(
        title=get_company_profile().assistant_title,
        version="0.2.0",
        lifespan=lifespan,
    )

    @app.exception_handler(AppError)
    async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict:
        gateway = OpenRouterGateway().config_check()
        checks = {
            "app_db": _app_db_health(),
            "business_db": business_db_health(),
            "redis": redis_health(),
            "qdrant": qdrant_health(),
            "llm_gateway": {
                "status": "configured" if gateway.configured else "not_configured",
                "reason": gateway.reason,
            },
        }
        hard = ("app_db", "business_db", "redis", "qdrant")
        status = "ready" if all(checks[k]["status"] in ("up",) for k in hard) else "degraded"
        return {"status": status, "checks": checks}

    @app.get("/api/auth/me")
    def me(user: CurrentUser = Depends(get_current_user)) -> dict:
        return {"id": user.id, "email": user.email, "role": user.role.value,
                "tenant": ({"company_id": user.tenant.company_id,
                            "deployment_id": user.tenant.deployment_id,
                            "profile_version": user.tenant.profile_version} if user.tenant else None)}

    # CORS: development frontend origin only (Vite dev server). In
    # production the SPA is served by this same process (see below), so
    # no cross-origin access is needed.
    from fastapi.middleware.cors import CORSMiddleware

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth_router)
    app.include_router(chat_router)
    app.include_router(query_router)
    app.include_router(documents_router)
    app.include_router(analysis_router)
    app.include_router(admin_router)
    app.include_router(company_router)
    app.include_router(table_intelligence_router)
    app.include_router(benchmark_router)

    # Production SPA serving (Phase 6): if frontend/dist exists, serve it
    # from this process so one port serves API + UI. API routes are
    # registered first and take precedence; the catch-all below only
    # handles non-API GETs (SPA client-side routing fallback).
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    from app.core.config import PROJECT_ROOT

    frontend_dist = PROJECT_ROOT / "frontend" / "dist"
    if frontend_dist.is_dir():
        assets_dir = frontend_dist / "assets"
        if assets_dir.is_dir():
            app.mount(
                "/assets",
                StaticFiles(directory=str(assets_dir)),
                name="frontend-assets",
            )

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa_fallback(full_path: str):
            if full_path.startswith(("api/", "health", "ready", "docs",
                                     "openapi.json", "redoc")):
                err = AppError("Not found")
                err.status_code = 404
                raise err
            candidate = frontend_dist / full_path
            if full_path and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(frontend_dist / "index.html"))

    return app


app = create_app()
