"""Where a person says yes or no. The card is built from looked-up facts, never from the agent's words.

A yes is a signed note tied to one exact change. It works once and expires in minutes.
"""

import hashlib
import json
import threading
import time
import uuid

import httpx
from fastapi import Header, HTTPException
from pydantic import BaseModel

from .events import emit
from .tokens import Signer, Verifier, bearer
from .web import make_app, need_key

ISSUER = "https://approvals.contoso.example"


class Change(BaseModel):
    action: str
    user_id: str
    group: str


class Ask(BaseModel):
    ticket: str
    agent: str
    technician: str
    change: Change
    note: str = ""


def change_hash(change: dict) -> str:
    return hashlib.sha256(json.dumps(change, sort_keys=True).encode()).hexdigest()


class Approvals:
    def __init__(self, issuer, identity: httpx.Client, directory: httpx.Client, executor: httpx.Client,
                 read_key: str, gate_key: str, signer: Signer | None = None, ttl: int = 300, wait: int = 3600):  # fmt: skip
        self.directory, self.executor, self.read_key, self.gate_key = directory, executor, read_key, gate_key
        self.signer, self.ttl, self.wait = signer or Signer(ISSUER), ttl, wait
        self.people = Verifier(issuer, "approvals", lambda: identity.get("/keys").raise_for_status().json())
        self.requests: dict[str, dict] = {}
        self.lock = threading.Lock()
        self.app = self._app()

    def card(self, r: dict) -> dict:
        h = {"x-key": self.read_key}
        u = self.directory.get(f"/users/{r['change']['user_id']}", headers=h).raise_for_status().json()
        g = self.directory.get(f"/groups/{r['change']['group']}", headers=h).raise_for_status().json()
        t = self.directory.get(f"/tickets/{r['ticket']}", headers=h).raise_for_status().json()
        return {
            "id": r["id"], "ticket": r["ticket"], "status": r["status"], "asked_through": r["technician"],
            "facts": {
                "person": u["displayName"], "person_id": u["id"],
 "asked_by_id": t["requester_id"],
 "is_for_the_person_who_asked": t["requester_id"] == u["id"], "job": u["jobTitle"], "department": u["department"],
                "account_on": u["enabled"], "can_be_admin": u["adminEligible"], "groups_now": u["groups"],
                "group_to_add": g["name"], "group_id": g["id"], "group_gives_admin": g["grantsAdmin"],
                "people_in_group": len(g["members"]),
            },
            "written_by_the_ai_do_not_trust": "".join(c for c in r["note"] if c.isprintable())[:300],
        }  # fmt: skip

    def _app(self):
        app = make_app("approvals")

        def approver(header):
            who = self.people.check(bearer(header))
            if "access.approver" not in who.get("roles", []):
                raise HTTPException(403, "approvers only")
            return who

        def get(rid) -> dict:
            if rid not in self.requests:
                raise HTTPException(404, "no such request")
            return self.requests[rid]

        @app.get("/keys")
        def keys():
            return self.signer.jwks()

        @app.post("/requests")
        def ask(a: Ask, x_key: str | None = Header(None)):
            need_key(x_key, self.gate_key)
            rid = uuid.uuid4().hex[:10]
            self.requests[rid] = {"id": rid, "status": "waiting", "asked_at": time.time(), **a.model_dump()}
            emit("approvals", "approval_requested", a.ticket, agent=a.agent, request_id=rid,
                 target=a.change.user_id, group=a.change.group)  # fmt: skip
            return {"id": rid}

        @app.get("/requests")
        def waiting(authorization: str | None = Header(None)):
            approver(authorization)
            return [self.card(r) for r in list(self.requests.values()) if r["status"] == "waiting"]

        @app.get("/requests/{rid}")
        def one(rid: str, authorization: str | None = Header(None)):
            approver(authorization)
            return self.card(get(rid))

        @app.post("/requests/{rid}/{answer}")
        def decide(rid: str, answer: str, authorization: str | None = Header(None)):
            who = approver(authorization)
            if answer not in ("approve", "deny"):
                raise HTTPException(404, "approve or deny")
            with self.lock:
                r = get(rid)
                if r["status"] != "waiting":
                    raise HTTPException(409, f"already {r['status']}")
                if time.time() - r["asked_at"] > self.wait:
                    r["status"] = "expired"
                    raise HTTPException(409, "expired")
                if who["sub"] in (r["technician"], r["change"]["user_id"]):
                    raise HTTPException(403, "you can't approve your own request")
                r["status"] = "approved" if answer == "approve" else "denied"
            emit("approvals", r["status"], r["ticket"], actor=who["sub"], request_id=rid)
            if answer == "deny":
                return {"status": "denied"}
            yes = self.signer.sign("executor", self.ttl, sub=who["sub"], agent=r["agent"], ticket=r["ticket"],
                                   change=change_hash(r["change"]))  # fmt: skip
            try:
                done = self.executor.post("/execute", json={"change": r["change"], "approval": yes})
                r["status"] = "done" if done.status_code == 200 else "refused"
                return {"status": r["status"], **done.json()}
            except (httpx.HTTPError, ValueError):
                r["status"] = "failed"
                raise HTTPException(502, "approved, but the write program could not be reached") from None

        @app.post("/agents/{agent_id}/block")
        def block(agent_id: str, x_key: str | None = Header(None)):
            need_key(x_key, self.gate_key)
            with self.lock:
                hit = [
                    r for r in self.requests.values() if r["agent"] == agent_id and r["status"] == "waiting"
                ]
                for r in hit:
                    r["status"] = "canceled"
            stop = self.executor.post(f"/agents/{agent_id}/block", headers={"x-key": self.gate_key})
            emit("approvals", "requests_canceled", agent_id, "warn", agent=agent_id, count=len(hit))
            return {"approvals_canceled": len(hit), "executor_stopped": stop.status_code == 200}

        return app
