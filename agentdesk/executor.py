"""The write program. The only part that can change the directory, and it trusts nobody.

It checks the approval itself, keeps its own list of safe groups, and looks at the account again right before
it acts. A used approval is recorded before the write, so a crash can't make it work twice.
"""

import sqlite3
import threading

import httpx
from fastapi import Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .approvals import ISSUER as APPROVALS
from .approvals import Change, change_hash
from .events import emit
from .tokens import TokenError, Verifier
from .web import DECISIONS, make_app, need_key

SAFE_GROUPS = {"Clinic-Staff": "Clinic", "Clinic-Schedule-Viewers": "Clinic", "Billing-Staff": "Billing"}


class Job(BaseModel):
    change: Change
    approval: str


class Executor:
    def __init__(self, approvals: httpx.Client, directory: httpx.Client, read_key: str, write_key: str,
                 gate_key: str, db: str = ":memory:", controls_off=()):  # fmt: skip
        self.directory, self.read_key, self.write_key, self.gate_key = (
            directory,
            read_key,
            write_key,
            gate_key,
        )
        self.controls_off = set(controls_off)
        self.approval = Verifier(
            APPROVALS, "executor", lambda: approvals.get("/keys").raise_for_status().json()
        )
        self.db = sqlite3.connect(db, check_same_thread=False)
        self.db.execute("create table if not exists used (jti text primary key)")
        self.db.execute("create table if not exists blocked (agent text primary key)")
        self.lock = threading.Lock()
        self.app = self._app()

    def problem(self, c: dict, yes: dict) -> str | None:
        """Return the reason to refuse, or None. Read top to bottom: the order is the design."""
        if yes.get("change") != change_hash(c):
            return "approval_is_for_a_different_change"
        if self.db.execute("select 1 from blocked where agent=?", (yes.get("agent"),)).fetchone():
            return "agent_switched_off"
        if c["action"] != "add":
            return "only_adding_is_allowed"
        if c["group"] not in SAFE_GROUPS and "safe_groups" not in self.controls_off:
            return "group_not_on_safe_list"
        h = {"x-key": self.read_key}
        user = self.directory.get(f"/users/{c['user_id']}", headers=h).raise_for_status().json()
        group = self.directory.get(f"/groups/{c['group']}", headers=h).raise_for_status().json()
        if group["grantsAdmin"] and "safe_groups" not in self.controls_off:
            return "group_gives_admin"
        if SAFE_GROUPS.get(c["group"], user["department"]) != user["department"]:
            return "group_is_for_another_department"
        if user["adminEligible"]:
            return "admin_account"
        if not user["enabled"]:
            return "account_disabled"
        if not user["practice"]:
            return "not_a_practice_account"
        # Checked here too, so a mistake in the rules alone can't change someone else's access.
        if "bind_target" not in self.controls_off:
            ticket = self.directory.get(f"/tickets/{yes.get('ticket')}", headers=h).raise_for_status().json()
            if ticket["requester_id"] != user["id"]:
                return "target_is_not_the_requester"
        return None

    def _app(self):
        app = make_app("executor")

        def refuse(rule, trace="", code=403):
            DECISIONS.labels("executor", "write", "deny", rule).inc()
            emit("executor", "write_refused", trace, "warn", rule=rule)
            return JSONResponse({"refused": rule}, code)

        @app.post("/execute")
        def execute(job: Job):
            try:
                yes = self.approval.check(job.approval)
            except TokenError as e:
                return refuse(f"approval_{e}", code=401)
            c, trace = job.change.model_dump(), yes.get("ticket", "")
            with self.lock:
                try:
                    rule = self.problem(c, yes)
                except httpx.HTTPError:
                    return refuse("directory_unavailable", trace, 503)
                if rule:
                    return refuse(rule, trace)
                try:
                    with self.db:
                        self.db.execute("insert into used values (?)", (yes["jti"],))
                except sqlite3.IntegrityError:
                    return refuse("approval_already_used", trace, 409)
                except sqlite3.Error:
                    return refuse("cannot_record_approval", trace, 503)  # no record, no change
                try:
                    self.directory.post(
                        f"/groups/{c['group']}/members",
                        json={"user_id": c["user_id"], "change_id": trace},
                        headers={"x-key": self.write_key},
                    ).raise_for_status()
                except httpx.HTTPError:
                    return refuse("write_failed_ask_again", trace, 502)
            DECISIONS.labels("executor", "write", "allow", "approved_change").inc()
            emit(
                "executor",
                "write_done",
                trace,
                actor=yes["sub"],
                agent=yes["agent"],
                target=c["user_id"],
                group=c["group"],
            )
            return {"done": c}

        @app.post("/agents/{agent_id}/block")
        def block(agent_id: str, x_key: str | None = Header(None)):
            need_key(x_key, self.gate_key)
            with self.db:
                self.db.execute("insert or ignore into blocked values (?)", (agent_id,))
            emit("executor", "agent_blocked", agent_id, "warn", agent=agent_id)
            return {"ok": True}

        return app
