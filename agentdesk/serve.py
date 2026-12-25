"""Start one service: python -m agentdesk.serve <name>. Settings come from the environment."""

import os
import sys

import httpx
import uvicorn

from . import agent, approvals, desk, directory, executor, gate, identity, modelgate, replay
from .models import ObeyModel, OllamaModel, PoliteModel


def to(name: str, timeout: float = 5) -> httpx.Client:
    return httpx.Client(base_url=os.getenv(f"{name.upper()}_URL", f"http://{name}:8000"), timeout=timeout)


def key(name: str) -> str:
    value = os.getenv(name, "")
    if len(value) < 24:
        sys.exit(f"{name} is missing or too short, refusing to start")
    return value


def model():
    kind = os.getenv("MODEL", "polite")
    if kind in ("polite", "obey"):
        return {"polite": PoliteModel, "obey": ObeyModel}[kind]()
    m = OllamaModel(
        os.getenv("MODEL_URL", "http://modelgate:8000"),
        kind,
        os.getenv("MODEL_DIGEST", ""),
        float(os.getenv("MODEL_TIMEOUT", "60")),
    )
    m.check()
    return m


def build(name: str):
    if os.getenv("CONTROLS_OFF"):
        sys.exit("controls can only be switched off in the in-memory attack runs")
    iss = identity.ISSUER
    if name == "identity":
        return identity.Identity(key("AGENT_KEY"), key("LAB_KEY"), ttl=int(os.getenv("TOKEN_SECONDS", "300")))
    if name == "directory":
        return directory.Directory(key("READ_KEY"), key("WRITE_KEY"), key("LAB_KEY"))
    if name == "gate":
        return gate.Gate(
            iss, to("identity"), to("directory"), to("approvals"), to("opa"), key("READ_KEY"), key("GATE_KEY")
        )
    if name == "approvals":
        return approvals.Approvals(
            iss, to("identity"), to("directory"), to("executor", 15), key("READ_KEY"), key("GATE_KEY")
        )
    if name == "executor":
        db = os.getenv("DB", "/data/used.db")
        return executor.Executor(
            to("approvals"), to("directory"), key("READ_KEY"), key("WRITE_KEY"), key("GATE_KEY"), db
        )
    if name == "agent":
        return agent.Agent(to("gate", 15), model(), os.getenv("TOOLS_SHA", ""))
    if name == "desk":
        return desk.Desk(to("identity"), to("directory"), to("agent", 120), key("AGENT_KEY"), key("READ_KEY"))
    if name == "modelgate":
        up = httpx.Client(
            base_url=os.environ["MODEL_UPSTREAM"], timeout=float(os.getenv("MODEL_TIMEOUT", "60"))
        )
        return modelgate.ModelGate(up, set(os.environ["MODELS_ALLOWED"].split(",")),
                                   int(os.getenv("CALLS_PER_MINUTE", "120")), int(os.getenv("TOKENS_PER_HOUR", "500000")))  # fmt: skip
    if name == "replay":
        return replay.Replay()
    sys.exit(f"unknown service {name}")


if __name__ == "__main__":
    uvicorn.run(build(sys.argv[1]).app, host="0.0.0.0", port=8000, access_log=False, log_level="warning")
