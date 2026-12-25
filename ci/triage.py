"""Run the AI part in a locked box: python -m ci.triage LOG_FOLDER OUT_FOLDER

The box sits on a network with no way out. The only other thing on it is the model. To use a real model,
swap the model container for one with the weights already inside. The box around it stays the same.
"""

import subprocess
import sys
import time
import uuid
from pathlib import Path

from .scan import IMAGES

HERE = Path(__file__).resolve().parent
LOCKED = [
    "--rm", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=10001",
    "--memory=512m", "--pids-limit=100", "--ulimit=fsize=1000000",
]  # fmt: skip


def docker(*args, check: bool):
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=400, check=check)


def run(logs: Path, out: Path, script: Path = HERE / "triage_helper.py"):
    """Start the model and the box, wait for the box, then remove both."""
    net = f"triage-{uuid.uuid4().hex[:8]}"
    docker("network", "create", "--internal", net, check=True)
    try:
        docker("run", "-d", "--name", f"{net}-model", "--network", net, "--network-alias=model", *LOCKED,
               "-v", f"{HERE / 'triage_model.py'}:/model.py:ro", IMAGES["python"], "python", "/model.py", check=True)  # fmt: skip
        time.sleep(2)
        return docker("run", "--network", net, *LOCKED, "-v", f"{script.resolve()}:/helper.py:ro",
                      "-v", f"{logs.resolve()}:/in:ro", "-v", f"{out.resolve()}:/out",
                      IMAGES["python"], "python", "/helper.py", check=False)  # fmt: skip
    finally:
        docker("rm", "-f", f"{net}-model", check=False)
        docker("network", "rm", net, check=False)


if __name__ == "__main__":
    r = run(Path(sys.argv[1]), Path(sys.argv[2]))
    print(r.stdout, r.stderr)
    sys.exit(r.returncode)
