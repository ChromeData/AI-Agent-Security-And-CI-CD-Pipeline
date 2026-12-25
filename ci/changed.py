"""Decide which jobs a change needs. A path nobody listed runs everything, so a new folder is never skipped."""

import argparse
import os
import subprocess
import sys

AREAS = ["python", "image", "terraform", "go", "workflows"]
# First match wins. "all" means run every area.
RULES = [
    (".github/", "all"),
    ("ci/", "all"),
    ("scripts/", "all"),
    ("terraform/", ["terraform", "python"]),
    ("policy/plan/", ["terraform", "python"]),
    ("policy/", ["python"]),
    ("deploy/", ["python"]),
    ("apps/second-app/Dockerfile", ["go", "python"]),
    ("apps/second-app/", ["go"]),
    ("agentdesk/", ["python", "image"]),
    ("Dockerfile", ["image", "python"]),
    (".dockerignore", ["image"]),
    ("pyproject.toml", ["python", "image"]),
    ("uv.lock", ["python", "image"]),
    ("compose.yaml", ["python"]),
    ("attacks/", ["python"]),
    ("tests/", ["python"]),
    ("sim/", ["python"]),
    ("people/", ["python"]),
    ("approver/", ["python"]),
    ("attacker/", ["python"]),
    ("monitoring/", ["python"]),
    ("build/", ["python"]),
    ("results/", []),
    ("docs/", []),
    ("LICENSE", []),
    ("README.md", []),
]


def areas(paths: list[str]) -> set[str]:
    need = set()
    for p in paths:
        hit = next((a for start, a in RULES if p.startswith(start)), "all")
        need |= set(AREAS) if hit == "all" else set(hit)
    return need


def changed(base: str) -> list[str] | None:
    """None means we can't tell, for example on the first push. Then everything runs."""
    if not base or set(base) == {"0"}:
        return None
    # --no-renames lists the old name too, so moving a file out of a folder still counts as a change there.
    r = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", base, "HEAD"], capture_output=True, check=False
    )
    return [p for p in r.stdout.decode().split("\0") if p] if r.returncode == 0 else None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="")
    paths = changed(p.parse_args().base)
    need = set(AREAS) if paths is None else areas(paths)
    lines = "".join(f"{a}={'true' if a in need else 'false'}\n" for a in AREAS)
    if out := os.getenv("GITHUB_OUTPUT"):
        with open(out, "a", encoding="utf-8") as f:
            f.write(lines)
    sys.stdout.write(lines)


if __name__ == "__main__":
    main()
