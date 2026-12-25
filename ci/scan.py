"""Run one scanner from its pinned image, then feed it a planted bad sample that it must refuse.

python -m ci.scan secrets | workflows | image NAME | parts NAME FILE
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGES = {
    "gitleaks": "ghcr.io/gitleaks/gitleaks:v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f",
    "trivy": "aquasec/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36",
    "actionlint": "rhysd/actionlint:1.7.12@sha256:b1934ee5f1c509618f2508e6eb47ee0d3520686341fec936f3b79331f9315667",
    "zizmor": "ghcr.io/zizmorcore/zizmor:1.33.1@sha256:ecd3ffe6158de1322e05a044ed43749bee12b1dccb7e1a7859bc6ac4b2a1c516",
    "python": "python:3.14-slim@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0",
}
# A repo can carry files and comments that quiet the secret scan. These settings ignore all of them.
STRICT = ("--ignore-gitleaks-allow", "--gitleaks-ignore-path=/none")
FOUND = 7  # the exit code we ask for, so a crash is never mistaken for a finding


def tool(name: str, folder: Path, *args, extra=()) -> int:
    cmd = ["docker", "run", "--rm", "-v", f"{folder}:/src:ro", "-w", "/src", *extra, IMAGES[name], *args]
    return subprocess.run(cmd, check=False).returncode


def expect(what: str, code: int, want: set[int]):
    if code not in want:
        sys.exit(f"FAIL {what}: exit code {code}, wanted {sorted(want)}")
    print(f"ok {what}")


def secrets():
    run = lambda folder, mode: tool(
        "gitleaks", folder, mode, "/src", "--no-banner", "--redact", f"--exit-code={FOUND}", *STRICT,
        extra=("-e", "GITLEAKS_CONFIG_TOML=[extend]\nuseDefault = true", "-e", "GIT_CONFIG_COUNT=1", "-e", "GIT_CONFIG_KEY_0=safe.directory", "-e", "GIT_CONFIG_VALUE_0=*"),
    )  # fmt: skip
    expect("no secrets in any commit", run(ROOT, "git"), {0})
    with tempfile.TemporaryDirectory(dir=ROOT / ".lab") as d:
        # Put together here so the fake key never sits in Git.
        Path(d, "app.env").write_text("GITHUB_TOKEN=" + "ghp_" + "x7Kq2LmN9pRsT4vW8yZaB3cD5eF6gH1jJ0uV\n")
        Path(d).chmod(0o755)
        expect("a planted key is caught", run(Path(d), "dir"), {FOUND})


def workflows():
    bad = ROOT / "ci" / "samples" / "bad-workflow"
    lint = lambda folder, names: tool("actionlint", folder, *names)
    names = [f".github/workflows/{p.name}" for p in sorted((ROOT / ".github" / "workflows").glob("*.yml"))]
    expect("workflows are valid", lint(ROOT, names), {0})
    expect("a broken workflow is caught", lint(bad, ["invalid.yml"]), {1})
    zizmor = lambda folder, path: tool("zizmor", folder, "--offline", "--min-severity=low", path)
    expect("workflows have no known holes", zizmor(ROOT, ".github/workflows"), {0})
    # 11 to 14 mean "found something", from low to high. Anything else is a crash.
    expect("a risky workflow is caught", zizmor(bad, "risky.yml"), {13, 14})


def image(name: str):
    from .exceptions import ignore_list  # needs PyYAML, which the triage job does not have

    with tempfile.TemporaryDirectory(dir=ROOT / ".lab") as d:
        Path(d, "ignore").write_text(ignore_list())
        Path(d).chmod(0o755)
        base = ("--severity=HIGH,CRITICAL", f"--exit-code={FOUND}", "--quiet", "--scanners=vuln")
        disk = ("-v", "/var/run/docker.sock:/var/run/docker.sock", "-v", "trivy-cache:/root/.cache")
        code = tool(
            "trivy", Path(d), "image", *base, "--ignore-unfixed", "--ignorefile=/src/ignore", name, extra=disk
        )
        expect(f"{name} has no serious flaw with a fix", code, {0})
    bad = ROOT / "ci" / "samples" / "bad-packages"
    expect("a planted old package is caught", tool("trivy", bad, "fs", *base, "/src", extra=disk), {FOUND})


def parts(name: str, out: str):
    """Write the list of everything inside the image, in SPDX form."""
    cmd = ["docker", "run", "--rm", "-v", "/var/run/docker.sock:/var/run/docker.sock", IMAGES["trivy"], "image",
           "--quiet", "--format=spdx-json", name]  # fmt: skip
    found = subprocess.run(cmd, capture_output=True, check=True).stdout
    if not json.loads(found).get("packages"):
        sys.exit("FAIL the parts list is empty")
    Path(out).write_bytes(found)


def main():
    (ROOT / ".lab").mkdir(exist_ok=True)
    what, *rest = sys.argv[1:]
    {"secrets": secrets, "workflows": workflows, "image": image, "parts": parts}[what](*rest)


if __name__ == "__main__":
    main()
