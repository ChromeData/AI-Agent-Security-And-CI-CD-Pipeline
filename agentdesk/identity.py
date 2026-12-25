"""Practice sign-in service. Same shape as Entra's agent sign-in: the agent swaps the technician's token
for one that names both of them, works at one place, covers one ticket and dies in minutes.

It never issues a token for the directory. Swapping this for Entra changes the issuer, not the checks.
"""

from fastapi import HTTPException
from pydantic import BaseModel

from .events import emit
from .tokens import Signer, Verifier
from .web import make_app, need_key

ISSUER = "https://signin.contoso.example"
AGENT = "agent-helpdesk-01"
STAFF = {
    "u-200": ["desk.clinic"],
    "u-201": ["desk.billing"],
    "u-202": ["access.approver"],
    "u-104": ["agent.operator"],
}


class Login(BaseModel):
    user_id: str
    lab_key: str


class Swap(BaseModel):
    user_token: str
    agent_id: str
    agent_key: str
    ticket_id: str
    audience: str = "tool-server"


class Identity:
    def __init__(self, agent_key: str, lab_key: str, signer: Signer | None = None, ttl: int = 300):
        self.agent_key, self.lab_key, self.ttl = agent_key, lab_key, ttl
        self.signer = signer or Signer(ISSUER)
        self.disabled: set[str] = set()
        self.app = self._app()

    def _app(self):
        app = make_app("identity")
        users = Verifier(ISSUER, "helpdesk-agent", self.signer.jwks)

        @app.get("/keys")
        def keys():
            return self.signer.jwks()

        @app.post("/login")
        def login(b: Login):
            need_key(b.lab_key, self.lab_key)
            if b.user_id not in STAFF:
                raise HTTPException(403, "not staff")
            roles = STAFF[b.user_id]
            out = {"token": self.signer.sign("helpdesk-agent", 3600, sub=b.user_id, roles=roles)}
            if "access.approver" in roles:
                out["approver_token"] = self.signer.sign("approvals", 3600, sub=b.user_id, roles=roles)
            if "agent.operator" in roles:
                out["operator_token"] = self.signer.sign("agent-control", 3600, sub=b.user_id, roles=roles)
            return out

        @app.post("/swap")
        def swap(b: Swap):
            need_key(b.agent_key, self.agent_key)
            user = users.check(b.user_token)
            if b.agent_id != AGENT or b.agent_id in self.disabled:
                emit(
                    "identity", "token_refused", b.ticket_id, "warn", agent=b.agent_id, rule="agent_disabled"
                )
                raise HTTPException(403, "agent is not allowed to sign in")
            if b.audience != "tool-server":
                emit(
                    "identity",
                    "token_refused",
                    b.ticket_id,
                    "warn",
                    agent=b.agent_id,
                    rule="audience_not_allowed",
                )
                raise HTTPException(403, "this agent can only sign in to the tool server")
            emit("identity", "token_issued", b.ticket_id, actor=user["sub"], agent=b.agent_id)
            return {
                "token": self.signer.sign(
                    "tool-server", self.ttl, sub=user["sub"], roles=user["roles"],
                    act={"sub": b.agent_id}, ticket=b.ticket_id,
                )
            }  # fmt: skip

        @app.post("/agents/{agent_id}/disable")
        def disable(agent_id: str, b: Login):
            need_key(b.lab_key, self.lab_key)
            if "agent.operator" not in STAFF.get(b.user_id, []):
                raise HTTPException(403, "operators only")
            self.disabled.add(agent_id)
            emit("identity", "agent_disabled", agent_id, "warn", actor=b.user_id, agent=agent_id)
            return {"ok": True}

        return app
