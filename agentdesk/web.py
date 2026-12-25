"""Small shared pieces for the web services."""

import hmac

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from .tokens import TokenError

REQUESTS = Counter(
    "desk_requests_total", "Requests by service, route and status", ["service", "route", "status"]
)
LATENCY = Histogram(
    "desk_request_seconds",
    "Request time",
    ["service", "route"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60),
)
DECISIONS = Counter("desk_decisions_total", "Rule decisions", ["service", "tool", "decision", "rule"])


def make_app(service: str) -> FastAPI:
    app = FastAPI(title=service, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def measure(request: Request, call_next):
        import time

        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = getattr(request.scope.get("route"), "path", "unmatched")
            if route not in ("/metrics", "/healthz"):
                REQUESTS.labels(service, route, str(status)).inc()
                LATENCY.labels(service, route).observe(time.perf_counter() - start)

    @app.exception_handler(TokenError)
    async def refused(_: Request, e: TokenError):
        return JSONResponse({"error": "refused", "reason": str(e)}, status_code=401)

    @app.get("/healthz")
    def health():
        return {"ok": True, "service": service}

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app


def need_key(given: str | None, expected: str):
    """Constant-time check of a service key. An unset key refuses everyone."""
    if not expected or not given or not hmac.compare_digest(given, expected):
        raise HTTPException(401, "service key refused")
