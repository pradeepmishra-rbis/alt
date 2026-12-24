"""Application entry point: middleware, errors, health and metrics."""

import hashlib
import logging
import time
import uuid
from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from aitp.api import demo
from aitp.api.routes import router
from aitp.config import get_settings
from aitp.platform import telemetry
from aitp.platform.db import session_scope
from aitp.platform.errors import DomainError

log = logging.getLogger("aitp.api")


class RateLimiter:
    """Fixed one-minute window per caller, shared through Redis. Without Redis, each process counts alone."""

    def __init__(self) -> None:
        url = get_settings().redis_url
        self.client = redis.Redis.from_url(url, socket_timeout=0.2, socket_connect_timeout=0.2) if url else None
        self.local: dict[str, int] = {}
        self.window = 0

    def allows(self, caller: str) -> bool:
        """Limit each token, and each address ten times higher so that changing tokens does not help."""
        limit = get_settings().rate_limit_per_minute
        address = caller.split("|")[0]
        return self._count(caller, limit) and self._count(address, limit * 10)

    def _count(self, caller: str, limit: int) -> bool:
        window = int(time.time() // 60)
        if self.client:
            try:
                key = f"rate:{window}:{caller}"
                count = int(self.client.incr(key))  # type: ignore[arg-type]
                if count == 1:
                    self.client.expire(key, 70)
                return count <= limit
            except redis.RedisError:
                log.warning("rate limit store is unavailable; counting locally")
        if window != self.window:
            self.local, self.window = {}, window
        self.local[caller] = self.local.get(caller, 0) + 1
        return self.local[caller] <= limit


@asynccontextmanager
async def lifespan(_: FastAPI):
    telemetry.setup("aitp-api")
    yield


app = FastAPI(
    title="Alternative Investment Transaction Platform",
    version="1.0.0",
    lifespan=lifespan,
    description="Demonstration platform. Synthetic data only. No real accounts, trades or institutions.",
)
limiter = RateLimiter()


def problem(status: int, code: str, message: str, details: dict | None = None) -> JSONResponse:
    span = telemetry.correlation_id.get()
    return JSONResponse(
        {"code": code, "message": message, "details": details or {}, "correlation_id": span}, status_code=status
    )


@app.middleware("http")
async def every_request(request: Request, call_next) -> Response:
    incoming = request.headers.get("x-correlation-id", "")
    value = incoming if 8 <= len(incoming) <= 64 and incoming.replace("-", "").isalnum() else uuid.uuid4().hex
    token = telemetry.correlation_id.set(value)
    started = time.perf_counter()
    status = 500
    try:
        from starlette.concurrency import run_in_threadpool

        caller = request.client.host if request.client else "unknown"
        bearer = request.headers.get("authorization", "")
        key = f"{caller}|{hashlib.sha256(bearer.encode()).hexdigest()[:16]}" if bearer else caller
        if request.url.path.startswith("/api/") and not await run_in_threadpool(limiter.allows, key):
            response: Response = problem(429, "rate_limited", "Too many requests. Try again in a minute.")
            response.headers["retry-after"] = "60"
        else:
            response = await call_next(request)
        status = response.status_code
        response.headers.update(
            {
                "x-correlation-id": value,
                "x-content-type-options": "nosniff",
                "referrer-policy": "no-referrer",
                "x-frame-options": "DENY",
                "cache-control": "no-store",
            }
        )
        return response
    finally:
        route = getattr(request.scope.get("route"), "path", "unmatched")
        telemetry.HTTP_SECONDS.labels(request.method, route, status).observe(time.perf_counter() - started)
        telemetry.correlation_id.reset(token)


@app.exception_handler(DomainError)
async def domain_error(_: Request, error: DomainError) -> JSONResponse:
    return problem(error.status, error.code, error.message, error.details)


@app.exception_handler(RequestValidationError)
async def invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
    fields = [{"field": ".".join(str(x) for x in e["loc"][1:]), "problem": e["msg"]} for e in error.errors()]
    return problem(422, "invalid_request", "Check the highlighted fields.", {"fields": fields})


@app.exception_handler(Exception)
async def unexpected(request: Request, error: Exception) -> JSONResponse:
    log.error("unhandled error on %s", request.url.path, exc_info=error)
    trace.get_current_span().record_exception(error)
    return problem(500, "unexpected", "Something went wrong. Quote the correlation ID when reporting it.")


@app.get("/health", tags=["service"], summary="The process is alive")
def health() -> dict:
    return {"status": "ok"}


@app.get("/ready", tags=["service"], summary="The process can reach its database")
def ready() -> dict:
    with session_scope() as session:
        session.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


app.include_router(router)
if get_settings().demo_mode:
    app.include_router(demo.router)
FastAPIInstrumentor.instrument_app(app, excluded_urls="health,ready,metrics")
