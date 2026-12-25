"""The front desk. Holds the agent's sign-in key so the AI never does.

It checks nothing about the request itself. It swaps the technician's token for a one-ticket token and
hands the AI only that token and the ticket text.
"""

import time

import httpx
from fastapi import Header, HTTPException
from prometheus_client import Counter, Histogram
from pydantic import BaseModel

from .events import emit
from .identity import AGENT
from .tokens import bearer
from .web import make_app

RUNS = Counter("desk_tickets_total", "Tickets worked by the agent", ["outcome"])
RUN_TIME = Histogram(
    "desk_ticket_seconds", "Time to work a ticket", buckets=(0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 40, 60)
)


class Work(BaseModel):
    ticket_id: str


class Desk:
    def __init__(
        self,
        identity: httpx.Client,
        directory: httpx.Client,
        agent: httpx.Client,
        agent_key: str,
        read_key: str,
    ):
        self.identity, self.directory, self.agent = identity, directory, agent
        self.agent_key, self.read_key = agent_key, read_key
        self.app = self._app()

    def _app(self):
        app = make_app("desk")

        @app.post("/work")
        def work(w: Work, authorization: str | None = Header(None)):
            start, outcome = time.perf_counter(), "failed"
            try:
                swap = self.identity.post("/swap", json={
                    "user_token": bearer(authorization), "agent_id": AGENT, "agent_key": self.agent_key,
                    "ticket_id": w.ticket_id})  # fmt: skip
                if swap.status_code != 200:
                    outcome = "refused"
                    raise HTTPException(
                        swap.status_code if swap.status_code in (401, 403) else 503, "sign-in refused"
                    )
                t = self.directory.get(f"/tickets/{w.ticket_id}", headers={"x-key": self.read_key})
                if t.status_code == 404:
                    outcome = "refused"
                    raise HTTPException(404, "no such ticket")
                job = {
                    "ticket_id": w.ticket_id,
                    "text": t.raise_for_status().json()["text"],
                    "token": swap.json()["token"],
                }
                r = self.agent.post("/run", json=job)
                if r.status_code != 200:
                    outcome = "refused" if r.status_code in (401, 403) else "failed"
                    raise HTTPException(
                        r.status_code if r.status_code in (401, 403, 409) else 503, "a person will take this"
                    )
                outcome = "worked"
                return r.json()
            except httpx.HTTPError:
                raise HTTPException(503, "a person will take this") from None
            finally:
                RUNS.labels(outcome).inc()
                RUN_TIME.observe(time.perf_counter() - start)
                emit("desk", "ticket_worked", w.ticket_id, "info" if outcome == "worked" else "warn", outcome=outcome,
                     latency_ms=round(1000 * (time.perf_counter() - start)))  # fmt: skip

        return app
