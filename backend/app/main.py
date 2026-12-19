"""TraceMind backend entrypoint and API middleware configuration."""

import re
import time
import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse

from app.api import evaluations, health, incidents, knowledge, remediations, simulator
from app.api.auth import require_api_access
from app.config import get_settings
from app.errors import install_error_handlers
from app.observability import prometheus_metrics, record_request

settings = get_settings()
structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.add_log_level,
        structlog.processors.JSONRenderer(),
    ],
    cache_logger_on_first_use=True,
)
logger = structlog.get_logger()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.environment != "development" and not settings.api_access_token:
        raise RuntimeError("API_ACCESS_TOKEN must be set outside development")
    logger.info("tracemind_backend_starting", environment=settings.environment)
    yield


app = FastAPI(
    title="TraceMind API",
    description=(
        "Agentic software reliability & root-cause analysis platform — "
        "backend API. See /docs for the interactive OpenAPI schema."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

install_error_handlers(app)


@app.middleware("http")
async def request_observability(request, call_next):
    supplied = request.headers.get("x-request-id", "")
    request_id = supplied if re.fullmatch(r"[A-Za-z0-9._-]{1,80}", supplied) else str(uuid.uuid4())
    request.state.request_id = request_id
    started = time.perf_counter()
    response = await call_next(request)
    elapsed = time.perf_counter() - started
    response.headers["X-Request-ID"] = request_id
    # The router stores the matched route on the shared scope after dispatch.
    route = getattr(request.scope.get("route"), "path", None)
    record_request(request.method, route, response.status_code, elapsed)
    logger.info(
        "http_request_complete",
        request_id=request_id,
        method=request.method,
        path=request.url.path,
        status_code=response.status_code,
        elapsed_seconds=round(elapsed, 6),
    )
    return response


@app.get("/metrics", include_in_schema=False, response_class=PlainTextResponse)
def metrics_endpoint():
    return prometheus_metrics()

# Permissive in dev; tighten before anything resembling a real deployment.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.environment == "development" else settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, prefix="/api")
app.include_router(incidents.router, prefix="/api", dependencies=[Depends(require_api_access)])
app.include_router(simulator.router, prefix="/api", dependencies=[Depends(require_api_access)])
app.include_router(remediations.router, prefix="/api", dependencies=[Depends(require_api_access)])
app.include_router(knowledge.router, prefix="/api", dependencies=[Depends(require_api_access)])
app.include_router(evaluations.router, prefix="/api", dependencies=[Depends(require_api_access)])
