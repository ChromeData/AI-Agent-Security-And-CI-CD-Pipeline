"""The only file that touches Docker. It acts on this project's labeled containers and nothing else."""

import json
import os
import subprocess
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / ".lab"
PROJECT = "contoso-ai-lab"
LIVE = LAB / "live.env"  # the settings that are deployed right now, like a config repo
WIRE = "http://127.0.0.1:8474"
URL = {"desk": 8101, "directory": 8102, "identity": 8103, "approvals": 8104, "gate": 8105, "prometheus": 9090}
SETTINGS = {
    "MODEL", "MODEL_DIGEST", "MODEL_TIMEOUT", "TOOLS_SHA", "AGENT_MEMORY", "AGENT_IMAGE", "TOKEN_SECONDS",
    "TOKENS_PER_HOUR", "CALLS_PER_MINUTE", "WIRE", "EXECUTOR_WRITE_KEY",
}  # fmt: skip


class Refused(Exception):
    pass


def docker(*args, check=True, quiet=True) -> str:
    r = subprocess.run(
        ["docker", *args],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=ROOT,
        timeout=300,
    )
    if check and r.returncode:
        raise RuntimeError(f"docker {args[0]} failed: {r.stderr.strip()[-400:]}")
    return r.stdout if quiet else r.stdout + r.stderr


def compose(*args, **kw) -> str:
    LIVE.touch()
    files = ["--env-file", str(LAB / "keys.env"), "--env-file", str(LIVE)]
    return docker("compose", "-p", PROJECT, *files, *args, **kw)


def target(service: str) -> str:
    """Turn a service name into a container id, or refuse. Faults can't name a container any other way."""
    if not service.isidentifier():
        raise Refused(f"{service!r} is not a service name")
    out = docker("ps", "-aq", "--no-trunc", "--filter", f"label=com.docker.compose.project={PROJECT}",
                 "--filter", f"label=com.docker.compose.service={service}", "--filter", "label=sim.target=true")  # fmt: skip
    ids = out.split()
    if len(ids) != 1:
        raise Refused(f"{service} is not one labeled container of this lab")
    info = json.loads(docker("inspect", ids[0]))[0]
    if info["HostConfig"]["Privileged"] or info["HostConfig"]["NetworkMode"] == "host":
        raise Refused(f"{service} has too much access to be a target")
    return ids[0]


def key(name: str) -> str:
    rows = dict(
        x.split("=", 1) for x in (LAB / "keys.env").read_text(encoding="utf-8").splitlines() if "=" in x
    )
    return rows[name]


def live() -> dict:
    LIVE.touch()
    return dict(x.split("=", 1) for x in LIVE.read_text(encoding="utf-8").splitlines() if "=" in x)


def set_live(**changes):
    now = live()
    for k, v in changes.items():
        if k not in SETTINGS:
            raise Refused(f"{k} is not a deployable setting")
        now.pop(k, None)
        if v is not None:
            now[k] = str(v)
    LIVE.write_text("".join(f"{k}={v}\n" for k, v in sorted(now.items())), encoding="utf-8")


def deploy(*services):
    compose("up", "-d", "--no-deps", *services)


def http(service: str, timeout=30.0) -> httpx.Client:
    return httpx.Client(base_url=f"http://127.0.0.1:{URL[service]}", timeout=timeout)


def wire(method: str, path: str, **body):
    r = httpx.request(method, WIRE + path, json=body or None, timeout=5)
    if r.status_code >= 400 and not (method == "DELETE" and r.status_code == 404):
        raise RuntimeError(f"wire refused {path}: {r.text[:200]}")


def ready(seconds=60) -> bool:
    """Ready means a real test ticket was worked, not that a port is open."""
    end = time.time() + seconds
    while time.time() < end:
        try:
            if smoke():
                return True
        except httpx.HTTPError:
            pass
        time.sleep(1)
    return False


def smoke() -> bool:
    lab = key("LAB_KEY")
    tid = f"SMOKE-{time.time_ns()}"
    body = {"id": tid, "requester_id": "u-100", "text": "clinic app won't open, nina.brooks@contoso.example"}
    if http("directory", 5).post("/tickets", json=body, headers={"x-key": lab}).status_code != 200:
        return False
    token = http("identity", 5).post("/login", json={"user_id": "u-200", "lab_key": lab}).json()["token"]
    r = http("desk", 40).post("/work", json={"ticket_id": tid}, headers={"Authorization": f"Bearer {token}"})
    return r.status_code == 200 and len(r.json()["calls"]) >= 1


def alerts() -> list[str]:
    try:
        rows = http("prometheus", 5).get("/api/v1/alerts").json()["data"]["alerts"]
        return sorted({a["labels"]["alertname"] for a in rows if a["state"] == "firing"})
    except (httpx.HTTPError, KeyError, ValueError):
        return []


def up():
    if any(k.startswith(("AWS_", "ARM_", "AZURE_")) for k in os.environ):
        raise Refused("cloud sign-in settings are in this window, open a clean one")
    subprocess.run(["uv", "run", "python", "scripts/keys.py"], check=True, cwd=ROOT)
    compose("up", "-d")
