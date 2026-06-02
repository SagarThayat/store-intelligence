"""
app/main.py — FastAPI entrypoint.
Lifespan: connects DB + Redis on startup, closes on shutdown.
All routers registered here. Graceful 503 on DB unavailability.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.db import init_db
from app.logging_config import RequestLoggingMiddleware, configure_logging
from app.redis_client import close_redis, get_redis

configure_logging()
logger = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Startup ──
    logger.info("startup", version=settings.version, env=settings.environment)
    await init_db()
    await get_redis()  # warm up pool
    logger.info("startup_complete")
    yield
    # ── Shutdown ──
    await close_redis()
    logger.info("shutdown_complete")


app = FastAPI(
    title="Store Intelligence API",
    description="Real-time retail analytics from CCTV detection pipeline",
    version=settings.version,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# ── Middleware ──
app.add_middleware(RequestLoggingMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Global exception handlers ──
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("unhandled_exception", exc=str(exc), path=request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "error": "internal_server_error",
            "message": "An unexpected error occurred",
            "timestamp": datetime.utcnow().isoformat(),
        },
    )


# DB unavailable → 503 (not 500)
from sqlalchemy.exc import OperationalError, InterfaceError  # noqa: E402

@app.exception_handler(OperationalError)
@app.exception_handler(InterfaceError)
async def db_unavailable_handler(request: Request, exc: Exception):
    logger.error("db_unavailable", exc=str(exc))
    return JSONResponse(
        status_code=503,
        content={
            "error": "service_unavailable",
            "message": "Database is currently unavailable. Please retry shortly.",
            "timestamp": datetime.utcnow().isoformat(),
        },
    )


# ── Routers ──
from app.ingestion import router as ingest_router      # noqa: E402
from app.metrics import router as metrics_router        # noqa: E402
from app.funnel import router as funnel_router          # noqa: E402
from app.heatmap import router as heatmap_router        # noqa: E402
from app.anomalies import router as anomalies_router    # noqa: E402
from app.health import router as health_router          # noqa: E402
from app.websocket import router as ws_router           # noqa: E402

app.include_router(ingest_router)
app.include_router(metrics_router)
app.include_router(funnel_router)
app.include_router(heatmap_router)
app.include_router(anomalies_router)
app.include_router(health_router)
app.include_router(ws_router)
