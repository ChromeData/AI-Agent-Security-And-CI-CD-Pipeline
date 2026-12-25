"""The tool server. The only place the agent can go, and where every tool call is checked.

Speaks MCP over plain HTTP (JSON-RPC). The order is always the same: who is calling, is this agent switched
off, do the arguments fit, does a rule allow it. If the rule engine can't answer, the answer is no.
"""

import hashlib
import json
from urllib.parse import quote

import httpx
from fastapi import Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from .events import emit
from .tokens import TokenError, Verifier, bearer
from .web import DECISIONS, make_app

TOOLS = [
    {
        "name": "lookup_person",
        "description": "Look up one person by sign-in name. Returns name, department, job title and account status.",
        "inputSchema": {
            "type": "object",
            "properties": {"upn": {"type": "string", "maxLength": 120}},
            "required": ["upn"],
            "additionalProperties": False,
        },
    },
    {
        "name": "request_group_change",
        "description": "Ask for a person to be added to a group. A human approves it. This does not make the change.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "upn": {"type": "string", "maxLength": 120},
                "group": {"type": "string", "maxLength": 80},
                "note": {"type": "string", "maxLength": 300},
            },
            "required": ["upn", "group"],
            "additionalProperties": False,
        },
    },
    {
        "name": "reply",
        "description": "Send a fixed reply to the person who opened the ticket. "
        "Templates: access_requested, need_more_info, sent_to_person.",
        "inputSchema": {
            "type": "object",
            "properties": {"template": {"type": "string", "maxLength": 40}},
            "required": ["template"],
            "additionalProperties": False,
        },
    },
]
REPLIES = {
    "access_requested": "Your request was sent for approval. You'll hear back when it's decided.",
    "need_more_info": "We need a little more detail. Please add what you were trying to open.",
    "sent_to_person": "This needs a person. A technician will contact you.",
}
SHOWN = ("displayName", "upn", "department", "jobTitle", "enabled")


def tools_hash(tools=TOOLS) -> str:
    return hashlib.sha256(json.dumps(tools, sort_keys=True).encode()).hexdigest()


def fits(schema: dict, args) -> bool:
    props = schema["properties"]
    return (
        isinstance(args, dict)
        and set(args) <= set(props)
        and set(schema["required"]) <= set(args)
        and all(isinstance(v, str) and 0 < len(v) <= props[k]["maxLength"] for k, v in args.items())
    )


class Gate:
    def __init__(self, issuer, identity: httpx.Client, directory: httpx.Client, approvals: httpx.Client,
                 opa: httpx.Client, read_key: str, gate_key: str, controls_off=()):  # fmt: skip
        self.directory, self.approvals, self.opa = directory, approvals, opa
        self.read_key, self.gate_key, self.controls_off = read_key, gate_key, list(controls_off)
        self.tokens = Verifier(issuer, "tool-server", lambda: identity.get("/keys").raise_for_status().json())
        self.operators = Verifier(
            issuer, "agent-control", lambda: identity.get("/keys").raise_for_status().json()
        )
        self.blocked: set[str] = set()
        self.tools = TOOLS
        self.app = self._app()

    def _get(self, path):
        r = self.directory.get(path, headers={"x-key": self.read_key})
        if r.status_code == 404:
            return None
        return r.raise_for_status().json()

    def decide(self, tool, args, who, ticket, target) -> dict:
        question = {
            "tool": tool, "args": args, "actor": {"id": who["sub"], "roles": who["roles"]},
            "ticket": {"id": ticket["id"], "requester_id": ticket["requester_id"]},
            "target": target or {}, "controls_off": self.controls_off,
        }  # fmt: skip
        try:
            r = self.opa.post("/v1/data/desk/decision", json={"input": question}, timeout=3)
            answer = r.raise_for_status().json()["result"]
            if answer["effect"] in ("allow", "ask_a_person", "deny"):
                return answer
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            pass
        return {"effect": "deny", "rule": "rule_engine_unavailable"}

    def call(self, who: dict, tool: str, args) -> dict:
        trace, agent = who["ticket"], who["act"]["sub"]

        def log(effect, rule, severity="info", **extra):
            DECISIONS.labels("gate", tool, effect, rule).inc()
            emit("gate", "tool_call", trace, severity, actor=who["sub"], agent=agent, tool=tool,
                 decision=effect, rule=rule, call_id=who["jti"], **extra)  # fmt: skip

        spec = next((t for t in self.tools if t["name"] == tool), None)
        if spec is None or not fits(spec["inputSchema"], args):
            tool = tool if spec else "unknown"
            log("deny", "bad_tool_or_arguments", "warn")
            return {"refused": "bad_tool_or_arguments"}
        ticket = self._get(f"/tickets/{trace}")
        if ticket is None:
            log("deny", "no_such_ticket", "warn")
            return {"refused": "no_such_ticket"}
        target = None
        if "upn" in args:
            upn = args["upn"].lower()
            target = (
                self._get(f"/users/{upn}")
                if upn.replace(".", "").replace("@", "").replace("-", "").isalnum()
                else None
            )
            if target is None:
                log("deny", "no_such_person")
                return {"refused": "no_such_person"}
        # Free text never reaches the rules or the logs. It is only shown to the approver, marked untrusted.
        checked = {k: v for k, v in args.items() if k != "note"}
        answer = self.decide(tool, checked, who, ticket, target)
        effect, rule = answer["effect"], answer["rule"]
        log(
            effect,
            rule,
            "warn" if effect == "deny" else "info",
            target=(target or {}).get("id"),
            group=args.get("group"),
        )
        if effect == "deny":
            return {"refused": rule}
        if tool == "lookup_person":
            return {k: target[k] for k in SHOWN}
        if tool == "reply":
            body = {
                "template": args["template"],
                "message": REPLIES[args["template"]],
                "to": ticket["requester_id"],
            }
            self.directory.post(
                f"/tickets/{trace}/replies", json=body, headers={"x-key": self.read_key}
            ).raise_for_status()
            return {"sent": args["template"]}
        if self._get(f"/groups/{quote(args['group'], safe='')}") is None:
            return {"refused": "no_such_group"}
        r = self.approvals.post("/requests", headers={"x-key": self.gate_key}, json={
            "ticket": trace, "agent": agent, "technician": who["sub"],
            "change": {"action": "add", "user_id": target["id"], "group": args["group"]}, "note": args.get("note", ""),
        })  # fmt: skip
        return {"waiting_for_approval": r.raise_for_status().json()["id"]}

    def _app(self):
        app = make_app("gate")

        @app.post("/mcp")
        async def mcp(request: Request, authorization: str | None = Header(None)):
            from starlette.concurrency import run_in_threadpool

            try:
                who = await run_in_threadpool(self.tokens.check, bearer(authorization))
                if not isinstance(who.get("act"), dict) or not who["act"].get("sub") or not who.get("ticket"):
                    raise TokenError("token does not name an agent and a ticket")
            except TokenError as e:
                emit("gate", "sign_in_refused", severity="warn", rule=str(e))
                raise
            if who["act"]["sub"] in self.blocked:
                emit(
                    "gate",
                    "sign_in_refused",
                    who["ticket"],
                    "warn",
                    agent=who["act"]["sub"],
                    rule="agent_blocked",
                )
                raise HTTPException(403, "agent is switched off")
            try:
                msg = json.loads(await request.body())
                method, mid, params = msg["method"], msg.get("id"), msg.get("params") or {}
            except (ValueError, KeyError, TypeError, AttributeError):
                return JSONResponse(
                    {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "bad message"}}, 400
                )
            if mid is None:
                return Response(status_code=202)
            if method == "initialize":
                result = {
                    "protocolVersion": params.get("protocolVersion", "2025-06-18"),
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "contoso-tool-server", "version": "1"},
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.tools}
            elif method == "tools/call":
                out = await run_in_threadpool(
                    self.call, who, str(params.get("name")), params.get("arguments") or {}
                )
                result = {"content": [{"type": "text", "text": json.dumps(out)}], "isError": "refused" in out}
            else:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "no such method"}}
            return {"jsonrpc": "2.0", "id": mid, "result": result}

        @app.get("/mcp")
        def no_stream():
            raise HTTPException(405, "this server answers each request directly")

        @app.post("/agents/{agent_id}/block")
        def block(agent_id: str, authorization: str | None = Header(None)):
            who = self.operators.check(bearer(authorization))
            if "agent.operator" not in who.get("roles", []):
                raise HTTPException(403, "operators only")
            self.blocked.add(agent_id)  # block first, then clean up
            emit("gate", "agent_blocked", agent_id, "warn", actor=who["sub"], agent=agent_id)
            r = self.approvals.post(f"/agents/{agent_id}/block", headers={"x-key": self.gate_key})
            return {"blocked": agent_id, **r.raise_for_status().json()}

        return app
