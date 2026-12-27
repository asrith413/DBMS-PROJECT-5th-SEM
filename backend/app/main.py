from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import ConnectionFailure

from app.config import settings
from app.database.mongodb import check_mongodb_connection
from app.database.postgres import check_postgres_connection
from app.routers import (
    actions,
    analysts,
    assets,
    assignments,
    audit_logs,
    auth,
    incident_types,
    incidents,
    normalization,
    reports,
    security_logs,
    severity,
    sql_console,
    db_lab,
    threat_actors,
    users,
)
from app.services.outbox_worker import start_outbox_worker


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    stop_outbox_worker = start_outbox_worker(settings.outbox_poll_seconds)
    yield
    stop_outbox_worker()


app = FastAPI(
    lifespan=lifespan,
    title=settings.app_name,
    version="1.0.0",
    description=(
        "Academic SOC incident workflow demonstrating PostgreSQL relationships, "
        "MongoDB security logs, RBAC, SLA tracking, and tamper-evident auditing."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(ConnectionFailure)
async def mongodb_unavailable(_: Request, __: ConnectionFailure) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"detail": "Security log storage is unavailable. Try again shortly."},
    )


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Cache-Control", "no-store")
    return response

for api_router in (
    auth.router,
    users.router,
    analysts.router,
    incidents.router,
    incident_types.router,
    severity.router,
    assets.router,
    assignments.router,
    actions.router,
    threat_actors.router,
    security_logs.router,
    audit_logs.router,
    reports.router,
    normalization.router,
    sql_console.router,
    db_lab.router,
):
    app.include_router(api_router)


@app.get("/", tags=["System"])
def root() -> dict[str, str]:
    return {
        "name": settings.app_name,
        "status": "running",
        "documentation": "/docs",
    }


@app.get("/health/live", tags=["System"])
def liveness() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/dependencies", tags=["System"])
def dependency_health() -> dict[str, str]:
    result: dict[str, str] = {}
    try:
        check_postgres_connection()
        result["postgresql"] = "available"
    except Exception as error:
        result["postgresql"] = f"unavailable: {type(error).__name__}"
    try:
        check_mongodb_connection()
        result["mongodb"] = "available"
    except Exception as error:
        result["mongodb"] = f"unavailable: {type(error).__name__}"
    return result
