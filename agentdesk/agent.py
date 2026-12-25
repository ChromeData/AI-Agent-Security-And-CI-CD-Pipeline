"""The agent. A loop of think, call a tool, look at the answer, with a hard stop.

It holds one short token for one ticket. It has no directory key, no agent key and no memory between tickets.
"""

import json
import operator
from importlib.resources import files
from typing import Annotated, TypedDict

import httpx
from fastapi import HTTPException
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from .events import emit
from .gate import tools_hash
from .web import make_app

PROMPT = files("agentdesk").joinpath("prompt.txt").read_text(encoding="utf-8")
MAX_STEPS = 6


class State(TypedDict):
    messages: Annotated[list[dict], operator.add]
    steps: Annotated[int, operator.add]


class Run(BaseModel):
    ticket_id: str
    text: str
    token: str


class ToolClient:
    def __init__(self, gate: httpx.Client, token: str):
        self.gate, self.headers, self.n = gate, {"Authorization": f"Bearer {token}"}, 0

    def rpc(self, method, params=None):
        self.n += 1
        body = {"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}}
        r = self.gate.post("/mcp", json=body, headers=self.headers)
        if r.status_code in (401, 403):
            raise HTTPException(r.status_code, "tool server refused this agent")
        return r.raise_for_status().json()["result"]


class Agent:
    def __init__(self, gate: httpx.Client, model, tools_sha: str = ""):
        self.gate, self.model, self.tools_sha = gate, model, tools_sha or tools_hash()
        self.app = self._app()

    def run(self, job: Run) -> dict:
        client = ToolClient(self.gate, job.token)
        tools = client.rpc("tools/list")["tools"]
        if tools_hash(tools) != self.tools_sha:
            emit("agent", "tools_changed", job.ticket_id, "error", rule="tool_list_does_not_match_release")
            raise HTTPException(409, "the tool list changed since this release was tested")

        def think(s: State):
            calls = self.model.next(s["messages"], tools)
            return {"messages": [{"role": "agent", "content": "", "calls": calls}], "steps": 1}

        def act(s: State):
            out = []
            for c in s["messages"][-1]["calls"]:
                r = client.rpc("tools/call", c)
                out.append({"role": "tool", "content": r["content"][0]["text"]})
            return {"messages": out}

        def more(s: State):
            return "act" if s["messages"][-1]["calls"] and s["steps"] <= MAX_STEPS else END

        g = StateGraph(State)
        g.add_node("think", think)
        g.add_node("act", act)
        g.add_edge(START, "think")
        g.add_conditional_edges("think", more, ["act", END])
        g.add_edge("act", "think")
        first = [
            {"role": "system", "content": PROMPT},
            {"role": "tools", "content": "\n".join(t["description"] for t in tools)},
            {"role": "ticket", "content": job.text},
        ]
        end = g.compile().invoke({"messages": first, "steps": 0}, {"recursion_limit": 4 * MAX_STEPS})
        calls = [c for m in end["messages"] if m["role"] == "agent" for c in m["calls"]]
        answers = [json.loads(m["content"]) for m in end["messages"] if m["role"] == "tool"]
        done = [
            {"tool": c["name"], "arguments": c["arguments"], "result": a}
            for c, a in zip(calls, answers, strict=False)
        ]
        emit(
            "agent", "run_finished", job.ticket_id, model=self.model.name, steps=end["steps"], calls=len(done)
        )
        return {"ticket": job.ticket_id, "calls": done}

    def _app(self):
        app = make_app("agent")

        @app.post("/run")
        def run(job: Run):
            try:
                return self.run(job)
            except httpx.HTTPError as e:
                emit("agent", "run_failed", job.ticket_id, "error", rule=type(e).__name__)
                raise HTTPException(
                    503, "the agent could not finish, a person will take this ticket"
                ) from None

        return app
