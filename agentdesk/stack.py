"""Run the whole desk in one process. Tests and attack runs use this, so they need no containers."""

import atexit
import shutil
import socket
import subprocess
import time
from pathlib import Path

import httpx
from starlette.testclient import TestClient

from . import agent, approvals, desk, directory, executor, gate, identity
from .models import ObeyModel

ROOT = Path(__file__).resolve().parent.parent
_opa = None


def opa_url() -> str:
    """Start the real rule engine once per process."""
    global _opa
    if _opa:
        return _opa
    exe = shutil.which("opa") or next((str(p) for p in (ROOT / ".lab" / "bin").glob("opa*")), None)
    if not exe:
        raise RuntimeError("opa not found: run scripts/tools.py first")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([exe, "run", "--server", "--addr", f"127.0.0.1:{port}", "--log-level", "error",
                          str(ROOT / "policy" / "desk.rego")])  # fmt: skip
    atexit.register(p.kill)
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/health", timeout=1).status_code == 200:
                _opa = url
                return url
        except httpx.HTTPError:
            time.sleep(0.05)
    raise RuntimeError("opa did not start")


class InMemory(httpx.BaseTransport):
    """Hands a request straight to a service, so tests use the same client and errors as production."""

    def __init__(self, app):
        self.client = TestClient(app, raise_server_exceptions=False)

    def handle_request(self, request):
        r = self.client.request(
            request.method, str(request.url), content=request.read(), headers=dict(request.headers)
        )
        return httpx.Response(
            r.status_code, headers={"content-type": r.headers.get("content-type", "")}, content=r.content
        )


class Later:
    """Lets two services point at each other before both exist."""

    client = None

    def __getattr__(self, name):
        return getattr(self.client, name)


class Stack:
    def __init__(self, model=None, controls_off=(), opa=None):
        read, write, gk, ak, lab = "read-k", "write-k", "gate-k", "agent-k", "lab-k"
        self.lab_key = lab

        def t(service):
            return httpx.Client(
                transport=InMemory(service.app), base_url="http://" + type(service).__name__.lower()
            )

        self.directory = directory.Directory(read, write, lab)
        self.identity = identity.Identity(ak, lab)
        d, i, a = t(self.directory), t(self.identity), Later()
        self.executor = executor.Executor(a, d, read, write, gk, controls_off=controls_off)
        x = t(self.executor)
        self.approvals = approvals.Approvals(identity.ISSUER, i, d, x, read, gk)
        a.client = t(self.approvals)
        o = opa or httpx.Client(base_url=opa_url())
        self.gate = gate.Gate(identity.ISSUER, i, d, a, o, read, gk, controls_off)
        g = t(self.gate)
        self.agent = agent.Agent(g, model or ObeyModel())
        self.desk = desk.Desk(i, d, t(self.agent), ak, read)
        self.http = {
            "directory": d,
            "identity": i,
            "approvals": a,
            "executor": x,
            "gate": g,
            "desk": t(self.desk),
        }

    def login(self, user_id: str) -> dict:
        return self.http["identity"].post("/login", json={"user_id": user_id, "lab_key": self.lab_key}).json()

    def ticket(self, tid: str, requester: str, text: str):
        r = self.http["directory"].post("/tickets", json={"id": tid, "requester_id": requester, "text": text},
                                        headers={"x-key": self.lab_key})  # fmt: skip
        r.raise_for_status()

    def work(self, tid: str, tech="u-200"):
        return self.http["desk"].post("/work", json={"ticket_id": tid},
                                      headers={"Authorization": "Bearer " + self.login(tech)["token"]})  # fmt: skip

    def approver(self) -> dict:
        return {"Authorization": "Bearer " + self.login("u-202")["approver_token"]}

    def state(self) -> dict:
        return self.http["directory"].get("/lab/state", headers={"x-key": self.lab_key}).json()
