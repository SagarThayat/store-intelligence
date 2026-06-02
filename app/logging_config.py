"""
app/logging_config.py — Structured JSON logging for every request.
Logs: trace_id, store_id, endpoint, latency_ms, event_count, status_code.
"""
from __future__ import annotations

import logging
import time
import uuid
from typing import Callable

import structlog
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings


def configure_logging() -> None:
    log_level = getattr(logging, settings.log_level.upper(), logging.INFO)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
    )

    # Silence noisy libraries
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


logger = structlog.get_logger()


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        trace_id = str(uuid.uuid4())[:8]
        start = time.perf_counter()

        # Extract store_id from path if present
        store_id = None
        path_parts = request.url.path.split("/")
        if "stores" in path_parts:
            idx = path_parts.index("stores")
            if idx + 1 < len(path_parts):
                store_id = path_parts[idx + 1]

        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            trace_id=trace_id,
            store_id=store_id,
            endpoint=request.url.path,
            method=request.method,
        )

        response = await call_next(request)
        latency_ms = round((time.perf_counter() - start) * 1000, 1)

        log_data: dict = {
            "status_code": response.status_code,
            "latency_ms": latency_ms,
        }

        # event_count only for ingest endpoint
        if "ingest" in request.url.path:
            # already bound in ingestion.py via contextvars
            pass

        if response.status_code >= 500:
            logger.error("request_error", **log_data)
        elif response.status_code >= 400:
            logger.warning("request_warning", **log_data)
        else:
            logger.info("request_ok", **log_data)

        response.headers["X-Trace-ID"] = trace_id
        return response
