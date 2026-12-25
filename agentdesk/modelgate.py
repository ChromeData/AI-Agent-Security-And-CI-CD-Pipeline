"""The only way to a model. Approved models only, with a limit on calls and on tokens.

Stops a looping agent or a stolen key from running up a bill, and keeps the agent off the open internet.
"""

import time
from collections import deque

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from prometheus_client import Counter

from .events import emit
from .web import make_app

TOKENS = Counter("desk_model_tokens_total", "Tokens used", ["model"])
REFUSED = Counter("desk_model_refused_total", "Model calls refused", ["rule"])


class ModelGate:
    def __init__(
        self, upstream: httpx.Client, allowed: set[str], calls_per_minute=120, tokens_per_hour=500_000
    ):
        self.up, self.allowed, self.cpm, self.tph = upstream, allowed, calls_per_minute, tokens_per_hour
        self.calls: deque = deque()
        self.used: deque = deque()
        self.app = self._app()

    def limit(self, now: float) -> str | None:
        while self.calls and self.calls[0] < now - 60:
            self.calls.popleft()
        while self.used and self.used[0][0] < now - 3600:
            self.used.popleft()
        if len(self.calls) >= self.cpm:
            return "too_many_calls"
        if sum(n for _, n in self.used) >= self.tph:
            return "token_budget_used"
        return None

    def _app(self):
        app = make_app("modelgate")

        @app.get("/api/tags")
        def tags():
            found = self.up.get("/api/tags").raise_for_status().json()["models"]
            return {"models": [m for m in found if m["name"] in self.allowed]}

        @app.post("/api/chat")
        async def chat(request: Request):
            from starlette.concurrency import run_in_threadpool

            body = await request.json()
            now = time.time()
            rule = "model_not_approved" if body.get("model") not in self.allowed else self.limit(now)
            if rule:
                REFUSED.labels(rule).inc()
                emit("modelgate", "model_refused", severity="warn", rule=rule)
                raise HTTPException(403 if rule == "model_not_approved" else 429, rule)
            self.calls.append(now)
            body["stream"] = False
            try:
                r = await run_in_threadpool(self.up.post, "/api/chat", json=body)
            except httpx.HTTPError as e:
                emit("modelgate", "model_failed", severity="error", rule=type(e).__name__)
                raise HTTPException(
                    504 if isinstance(e, httpx.TimeoutException) else 502, "model unavailable"
                ) from None
            out = r.json()
            n = out.get("prompt_eval_count", 0) + out.get("eval_count", 0)
            self.used.append((now, n))
            TOKENS.labels(body["model"]).inc(n)
            return JSONResponse(out, r.status_code)

        return app
