# Every route returns a Pydantic response model; every exception (ours or FastAPI's own) is caught
# by the global handler below and returned as {"error", "error_type"} JSON, never a raw traceback.
import collections
import asyncio
import statistics
import time
import hmac
import threading
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import psycopg
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from nusalens.config import settings
from nusalens.warehouse.migrations.runner import MIGRATIONS_DIR

if TYPE_CHECKING:
    from nusalens.pipeline import Pipeline
    from nusalens.retrieval.hybrid_search import HybridSearcher

@asynccontextmanager
async def lifespan(app):
    if settings.api_public_mode and len(settings.api_key.get_secret_value()) < 32:
        raise RuntimeError('Public mode requires API_KEY with at least 32 characters')
    if settings.api_public_mode and (settings.db_password == 'nusalens'
                                    or settings.db_ro_password == 'readonly_pass'):
        raise RuntimeError('Public mode requires replacing development database credentials')
    if settings.api_max_concurrent < 1:
        raise RuntimeError('API_MAX_CONCURRENT must be positive')
    if not 0 <= settings.api_max_queued <= 32 or not 0 < settings.api_queue_wait_s <= 30:
        raise RuntimeError('API queue must be bounded to 0..32 requests and at most 30 seconds')
    if settings.api_public_mode and settings.api_preload_models:
        get_pipeline()
    yield


app = FastAPI(title="NusaLens API", version="0.1.0", lifespan=lifespan,
              docs_url=None if settings.api_public_mode else '/docs',
              redoc_url=None if settings.api_public_mode else '/redoc')

_pipeline: Any | None = None
_searcher: Any | None = None
_initialization_lock = threading.Lock()


def get_pipeline() -> "Pipeline":
    global _pipeline
    if _pipeline is None:
        # Keep model-backed imports out of startup/readiness checks.  This lets the API surface
        # report missing Docker/Ollama/index dependencies without importing ML packages/models.
        from nusalens.pipeline import Pipeline
        with _initialization_lock:
            if _pipeline is None:
                _pipeline = Pipeline()
    return _pipeline


def get_searcher() -> "HybridSearcher":
    global _searcher
    if _searcher is None:
        from nusalens.retrieval.hybrid_search import HybridSearcher
        with _initialization_lock:
            if _searcher is None:
                _searcher = HybridSearcher(settings.db_dsn, device="cpu")
    return _searcher


def readiness() -> dict[str, str]:
    """Return dependency states without constructing models or running a user query."""
    state = {"database": "unavailable", "migrations": "unavailable", "index": "unavailable", "ollama": "unavailable"}
    try:
        with psycopg.connect(settings.db_dsn, connect_timeout=5) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
            state["database"] = "ok"
            cur.execute("SELECT to_regclass('public.schema_migrations')")
            if cur.fetchone()[0] is None:
                state["migrations"] = "missing"
            else:
                cur.execute("SELECT count(*) FROM schema_migrations")
                applied = cur.fetchone()[0]
                expected = len(list(Path(MIGRATIONS_DIR).glob("[0-9][0-9][0-9]_*.sql")))
                state["migrations"] = "ok" if applied >= expected else f"pending ({applied}/{expected})"
                if state["migrations"] == "ok":
                    cur.execute("SELECT count(*) FROM chunks")
                    n_chunks = cur.fetchone()[0]
                    state["index"] = "ok" if n_chunks else "empty"
    except Exception:
        # The detail belongs in server logs, not an unauthenticated readiness response.
        pass

    try:
        response = httpx.get(f"{settings.llm_endpoint}/api/tags", timeout=3.0)
        response.raise_for_status()
        available = {model["name"] for model in response.json().get("models", [])}
        required = {settings.generator_model, settings.text2sql_model, settings.router_model}
        missing = required - available
        state["ollama"] = "ok" if not missing else f"missing models: {', '.join(sorted(missing))}"
    except Exception:
        pass
    return state


def require_ready(*requirements: str) -> None:
    state = readiness()
    missing = {name: state[name] for name in requirements if state[name] != "ok"}
    if missing:
        detail = "; ".join(f"{name}={value}" for name, value in missing.items())
        raise HTTPException(status_code=503, detail=f"service unavailable: {detail}")


# ---------------------------------------------------------------------------
# In-memory rate limit: fixed 60s window, per client IP.
# ---------------------------------------------------------------------------

RATE_LIMIT_PER_MINUTE = 30
_request_log: dict[str, collections.deque] = collections.defaultdict(collections.deque)


class RateLimitMiddleware:
    """Small ASGI middleware; avoids BaseHTTPMiddleware's streaming/task-group edge cases."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        client = scope.get("client")
        client_ip = client[0] if client else "unknown"
        now = time.time()
        window = _request_log[client_ip]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= RATE_LIMIT_PER_MINUTE:
            response = JSONResponse(
                status_code=429,
                content={"error": f"rate limit exceeded: {RATE_LIMIT_PER_MINUTE} requests per 60s", "error_type": "RateLimited"},
            )
            await response(scope, receive, send)
            return
        window.append(now)
        await self.app(scope, receive, send)


app.add_middleware(RateLimitMiddleware)


class PublicAccessMiddleware:
    """Reject unauthenticated, oversized, and excess work before model execution."""

    def __init__(self, app):
        self.app = app
        self.slots = threading.BoundedSemaphore(max(1, settings.api_max_concurrent))
        self.waiters = collections.deque()
        self.queue_lock = threading.Lock()

    async def acquire(self, receive, rejection=None):
        with self.queue_lock:
            if not self.waiters and self.slots.acquire(blocking=False):
                return True
            if len(self.waiters) >= settings.api_max_queued:
                if rejection is not None:
                    rejection['code'] = 'capacity_full'
                return False
            marker = object()
            self.waiters.append(marker)
        disconnected = asyncio.create_task(receive())
        deadline = time.monotonic() + settings.api_queue_wait_s
        try:
            while time.monotonic() < deadline:
                if disconnected.done() and disconnected.result().get('type') == 'http.disconnect':
                    if rejection is not None:
                        rejection['code'] = 'client_disconnected'
                    return False
                with self.queue_lock:
                    if self.waiters[0] is marker and self.slots.acquire(blocking=False):
                        self.waiters.popleft()
                        return True
                await asyncio.sleep(.01)
            if rejection is not None:
                rejection['code'] = 'queue_wait_expired'
            return False
        finally:
            disconnected.cancel()
            with self.queue_lock:
                if marker in self.waiters:
                    self.waiters.remove(marker)

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        headers = dict(scope.get('headers', []))
        async def reject(status, detail, retry=False, code=None):
            content = {'detail': detail}
            if code is not None:
                content['code'] = code
            response = JSONResponse(status_code=status, content=content,
                                    headers={'Retry-After':'5'} if retry else None)
            await response(scope, receive, send)
        if settings.api_public_mode:
            secret = settings.api_key.get_secret_value()
            if len(secret) < 32:
                return await reject(503, 'public access is not configured')
            supplied = headers.get(b'authorization', b'')
            if not hmac.compare_digest(supplied, b'Bearer ' + secret.encode('utf-8')):
                return await reject(401, 'authentication required')
        try:
            length = int(headers.get(b'content-length', b'0'))
        except ValueError:
            return await reject(400, 'invalid content length')
        if length < 0 or length > settings.api_max_body_bytes:
            return await reject(413, 'request body too large')
        # Buffer within the bound, including chunked requests without Content-Length.
        messages = []
        size = 0
        while True:
            message = await receive()
            messages.append(message)
            size += len(message.get('body', b''))
            if size > settings.api_max_body_bytes:
                return await reject(413, 'request body too large')
            if message['type'] == 'http.disconnect' or not message.get('more_body', False):
                break
        async def replay():
            return messages.pop(0) if messages else await receive()
        guarded = scope.get('path') in {'/ask','/search','/sql'}
        rejection = {}
        acquired = await self.acquire(receive, rejection) if guarded else False
        if guarded and not acquired:
            detail = ('queue wait expired; retry later' if rejection.get('code') == 'queue_wait_expired'
                      else 'service busy; retry later')
            return await reject(503, detail, retry=True, code=rejection.get('code'))
        try:
            await self.app(scope, replay, send)
        finally:
            if acquired:
                self.slots.release()


app.add_middleware(PublicAccessMiddleware)


@app.exception_handler(Exception)
async def global_error_handler(request: Request, exc: Exception) -> JSONResponse:
    # Do not leak DSNs, SQL, or internal topology through an HTTP error.
    return JSONResponse(status_code=500, content={"error": "internal server error", "error_type": type(exc).__name__})


@app.exception_handler(psycopg.OperationalError)
@app.exception_handler(psycopg.InterfaceError)
async def database_error_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": "database temporarily unavailable; retry later", "code": "database_unavailable"},
                        headers={"Retry-After": "5"})


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000, description="a question in Indonesian")

    @field_validator("question", mode="before")
    @classmethod
    def trim_question(cls, value):
        return value.strip() if isinstance(value, str) else value


class SourceModel(BaseModel):
    title: str
    url: str | None = None


class ChunkModel(BaseModel):
    chunk_id: str
    text: str
    title: str | None = None
    url: str | None = None


class AskResponse(BaseModel):
    route: str
    route_source: str
    answer: str
    sources: list[SourceModel] = Field(default_factory=list)
    sql: str | None = None
    confidence: float
    abstained: bool
    status: Literal["answered", "partial", "abstained"] = "answered"
    evidence_chunks: list[ChunkModel] = Field(default_factory=list)
    per_stage_latency_ms: dict = Field(default_factory=dict)


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    k: int = Field(default=8, ge=1, le=20)

    @field_validator("query", mode="before")
    @classmethod
    def trim_query(cls, value):
        return value.strip() if isinstance(value, str) else value


class SearchResponse(BaseModel):
    chunks: list[ChunkModel]


class SqlRequest(BaseModel):
    sql: str = Field(min_length=1, max_length=2000, description="a single read-only SELECT over v_indicator_series")


class SqlResponse(BaseModel):
    sql: str
    columns: list[str]
    rows: list[list]


class IndicatorModel(BaseModel):
    code: str
    name_id: str
    name_en: str
    unit: str | None = None
    topic: str | None = None


class IndicatorsResponse(BaseModel):
    indicators: list[IndicatorModel]
    n: int


class HealthResponse(BaseModel):
    status: str
    database: str
    migrations: str
    index: str
    ollama: str


class MetricsResponse(BaseModel):
    query_count: int
    mean_latency_ms_per_stage: dict[str, float]
    abstain_rate: float
    route_distribution: dict[str, int]


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    state = readiness()
    return HealthResponse(status="ok" if all(value == "ok" for value in state.values()) else "degraded", **state)


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest) -> AskResponse:
    require_ready("database", "migrations", "index", "ollama")
    result = get_pipeline().answer(req.question)
    return AskResponse(
        route=result.route, route_source=result.route_source, answer=result.summary,
        sources=[SourceModel(title=s.title, url=s.url) for s in result.sources],
        sql=result.sql, confidence=result.confidence, abstained=result.abstained,
        status=getattr(result, "status", "abstained" if result.abstained else "answered"),
        evidence_chunks=getattr(result, "evidence_chunks", []),
        per_stage_latency_ms=result.per_stage_latency_ms,
    )


@app.post("/search", response_model=SearchResponse)
def search(req: SearchRequest) -> SearchResponse:
    require_ready("database", "migrations", "index")
    hits, _retrieve_ms, _rerank_ms = get_searcher().search_rrf_rerank_exp_timed(req.query, k=req.k)
    doc_ids = list(dict.fromkeys(h.doc_id for h, _ in hits))
    titles: dict[str, tuple] = {}
    if doc_ids:
        with psycopg.connect(settings.db_dsn) as conn, conn.cursor() as cur:
            cur.execute("SELECT doc_id, title, url FROM documents WHERE doc_id = ANY(%s)", (doc_ids,))
            titles = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
    return SearchResponse(chunks=[
        ChunkModel(chunk_id=h.chunk_id, text=h.text, title=titles.get(h.doc_id, (None, None))[0],
                   url=titles.get(h.doc_id, (None, None))[1])
        for h, _ in hits
    ])


@app.post("/sql", response_model=SqlResponse)
def run_sql(req: SqlRequest) -> SqlResponse:
    require_ready("database", "migrations")
    from nusalens.agents.sql_guard import execute_readonly, validate_sql

    result = validate_sql(req.sql, settings.db_dsn)
    if not result.ok:
        raise HTTPException(status_code=400, detail=result.reason)
    cols, rows = execute_readonly(result.sql, settings.db_ro_dsn, dsn_for_explain=settings.db_dsn)
    # Postgres NUMERIC comes back as Decimal, which Pydantic serializes to a JSON string rather
    # than a number; cast to float so clients (the UI's chart included) get real numeric JSON.
    out_rows = [[float(v) if isinstance(v, Decimal) else v for v in r] for r in rows]
    return SqlResponse(sql=result.sql, columns=cols, rows=out_rows)


@app.get("/indicators", response_model=IndicatorsResponse)
def indicators() -> IndicatorsResponse:
    require_ready("database", "migrations")
    with psycopg.connect(settings.db_dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT code, name_id, name_en, unit, topic FROM dim_indicator ORDER BY name_id")
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, row)) for row in cur.fetchall()]
    return IndicatorsResponse(indicators=[IndicatorModel(**r) for r in rows], n=len(rows))


@app.get("/metrics", response_model=MetricsResponse)
def metrics() -> MetricsResponse:
    require_ready("database", "migrations")
    with psycopg.connect(settings.db_dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT route, abstained, per_stage_latency_ms FROM query_log")
        rows = cur.fetchall()

    route_distribution: dict[str, int] = collections.Counter()
    abstain_flags = []
    stage_values: dict[str, list[float]] = collections.defaultdict(list)
    for route, abstained, latency in rows:
        route_distribution[route or "unknown"] += 1
        if abstained is not None:
            abstain_flags.append(bool(abstained))
        for stage, ms in (latency or {}).items():
            stage_values[stage].append(ms)

    mean_latency = {stage: round(statistics.mean(values), 2) for stage, values in stage_values.items()}
    abstain_rate = (sum(abstain_flags) / len(abstain_flags)) if abstain_flags else 0.0

    return MetricsResponse(
        query_count=len(rows),
        mean_latency_ms_per_stage=mean_latency,
        abstain_rate=round(abstain_rate, 4),
        route_distribution=dict(route_distribution),
    )
