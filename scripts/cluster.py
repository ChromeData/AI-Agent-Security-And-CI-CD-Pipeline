"""The release lab on a small local Kubernetes cluster.

python scripts/cluster.py up        build the cluster, then let Argo CD fill it from GitHub
python scripts/cluster.py traffic   send tickets to staging, so a canary has something to be judged on
python scripts/cluster.py down      delete the cluster
"""

import argparse
import hashlib
import json
import os
import platform
import re
import stat
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import keys

LAB, NAME = ROOT / ".lab", "contoso-ai-lab"
K3D_URL = "https://github.com/k3d-io/k3d/releases/download/v5.9.0/"
K3D = {
    "Windows": ("k3d-windows-amd64.exe", "49d0b9c796f5b8ba6f58a1dd5469e8b7b34bf9b6ce9078633eedb2789680a034"),
    "Linux": ("k3d-linux-amd64", "06d8f25bc3a971c4eb29e0ff08429b180402db0f4dec838c9eac427e296800a0"),
}
ARGOCD = (
    "https://raw.githubusercontent.com/argoproj/argo-cd/v3.6.7/manifests/install.yaml",
    "d66136c93d0bb5af563e5dc784dfdf1276e13a2e2dbcd559454c84ebebcfbb04",
)
ROLLOUTS = (
    "https://github.com/argoproj/argo-rollouts/releases/download/v1.11.0/install.yaml",
    "8ba1b15e22b4d1a38b12893af295fa803a925ac456aac8dda97f7149fdddcffc",
)
HELM = "alpine/helm@sha256:aef9b56f64e866207d9591d0abd8f6d767b36aadd12edf68f8a719716d9d29c9"
POLICY_CONTROLLER = "3a92eeec3b1629122320c9e5e27210f0d4b04c3303ea121873c245fe6b21a95e"
ENV = {**os.environ, "KUBECONFIG": str(LAB / "kube.yaml")}
PORTS = {"desk": 9101, "directory": 9102, "identity": 9103, "approvals": 9104}


def same(data: bytes, want: str, name: str) -> bytes:
    if hashlib.sha256(data).hexdigest() != want:
        sys.exit(f"{name} does not match its pinned fingerprint, refusing to use it")
    return data


def fetch(out: Path, url: str, want: str) -> Path:
    if not out.exists() or hashlib.sha256(out.read_bytes()).hexdigest() != want:
        with urllib.request.urlopen(url, timeout=300) as r:
            data = same(r.read(), want, out.name)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
    return out


def k3d() -> str:
    name, want = K3D[platform.system()]
    out = fetch(LAB / "bin" / ("k3d.exe" if platform.system() == "Windows" else "k3d"), K3D_URL + name, want)
    out.chmod(out.stat().st_mode | stat.S_IEXEC)
    return str(out)


def policy_controller() -> Path:
    out = LAB / "policy-controller.yaml"
    if not out.exists() or hashlib.sha256(out.read_bytes()).hexdigest() != POLICY_CONTROLLER:
        chart = [
            "template",
            "policy-controller",
            "policy-controller",
            "--version",
            "0.10.8",
            "--include-crds",
        ]
        chart += ["--repo", "https://sigstore.github.io/helm-charts", "--namespace", "cosign-system"]
        made = subprocess.run(["docker", "run", "--rm", HELM, *chart], check=True, stdout=subprocess.PIPE)
        out.write_bytes(same(made.stdout, POLICY_CONTROLLER, out.name))
    return out


def kubectl(*a, quiet=False, **k):
    return subprocess.run(
        ["kubectl", *a], env=ENV, check=True, stdout=subprocess.DEVNULL if quiet else None, **k
    )


def up():
    keys.main()
    tool = k3d()
    parts = {
        "argocd": fetch(LAB / "argocd.yaml", *ARGOCD),
        "argo-rollouts": fetch(LAB / "rollouts.yaml", *ROLLOUTS),
        "cosign-system": policy_controller(),
    }
    print("tools match their fingerprints", flush=True)
    make = [
        tool,
        "cluster",
        "create",
        NAME,
        "--servers",
        "1",
        "--agents",
        "0",
        "--api-port",
        "127.0.0.1:6550",
    ]
    make += [
        "--kubeconfig-update-default=false",
        "--kubeconfig-switch-context=false",
        "--wait",
        "--timeout",
        "180s",
    ]
    subprocess.run(make, check=True, capture_output=True)
    conf = subprocess.run(
        [tool, "kubeconfig", "get", NAME], check=True, capture_output=True, text=True
    ).stdout
    # Its own file, so this never touches the clusters in your normal kubectl settings.
    (LAB / "kube.yaml").write_text(
        re.sub(r"https://[^:]+:6550", "https://127.0.0.1:6550", conf), encoding="utf-8"
    )
    print("cluster is up", flush=True)
    for space, file in parts.items():
        kubectl("create", "namespace", space, quiet=True)
        kubectl("apply", "-n", space, "--server-side", "-f", str(file), quiet=True)
    for space in parts:
        kubectl(
            "-n", space, "wait", "deploy", "--all", "--for=condition=Available", "--timeout=420s", quiet=True
        )
    print("Argo CD, Argo Rollouts and the image check are ready", flush=True)
    kubectl("apply", "-f", str(ROOT / "deploy/k8s/cluster"), "-f", str(ROOT / "policy/admission"), quiet=True)
    for space in ("staging", "production"):
        secret = ["create", "secret", "generic", "desk-keys", f"--from-env-file={LAB / 'keys.env'}"]
        kubectl("-n", space, *secret, quiet=True)
    kubectl("apply", "-f", str(ROOT / "deploy/k8s/argocd/project.yaml"), quiet=True)
    kubectl("apply", "-f", str(ROOT / "deploy/k8s/argocd/apps.yaml"), quiet=True)
    for _ in range(90):
        ask = [
            "kubectl",
            "-n",
            "argocd",
            "get",
            "application",
            "desk-staging",
            "-o",
            "jsonpath={.status.health.status}",
        ]
        if subprocess.run(ask, check=False, env=ENV, capture_output=True, text=True).stdout == "Healthy":
            print(f"staging is healthy. To look around, point KUBECONFIG at {LAB / 'kube.yaml'}")
            return
        time.sleep(4)
    sys.exit("staging is not healthy yet. Look with: kubectl -n argocd get applications")


def traffic(seconds: float, rate: float):
    from sim import lab
    from sim.events import Log
    from sim.traffic import Hospital

    stop, live = threading.Event(), {}

    def forward(service, port):
        """Kubernetes ends the connection each time a release replaces the pod, so open it again."""
        while not stop.is_set():
            cmd = ["kubectl", "-n", "staging", "port-forward", f"svc/{service}", f"{port}:8000"]
            live[service] = subprocess.Popen(
                cmd, env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            live[service].wait()
            stop.wait(1)

    for s, p in PORTS.items():
        threading.Thread(target=forward, args=(s, p), daemon=True).start()
    time.sleep(4)
    lab.URL.update(PORTS)
    h = Hospital(Log("cluster"), seconds, rate)
    h.start()
    try:
        end = time.time() + seconds
        while time.time() < end:
            time.sleep(min(30, max(0.1, end - time.time())))
            now = time.time() - h.t0
            s = h.summary(now - 30, now)
            print(
                f"{now:5.0f}s  {s['tickets']} tickets, {s['right']} right, {s['failed']} failed", flush=True
            )
    finally:
        h.finish()
        stop.set()
        for p in live.values():
            p.kill()
    print(json.dumps(h.summary(), indent=1))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("do", choices=["up", "traffic", "down"])
    p.add_argument("--seconds", type=float, default=900)
    p.add_argument("--rate", type=float, default=3, help="tickets a second")
    a = p.parse_args()
    if a.do == "up":
        up()
    elif a.do == "traffic":
        traffic(a.seconds, a.rate)
    else:
        subprocess.run([k3d(), "cluster", "delete", NAME], check=True)


if __name__ == "__main__":
    main()
