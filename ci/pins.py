"""Fail if any action or image could change without a commit here.

Actions need a full 40 character commit and the version in a comment. Images need a sha256 digest.
"""

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SHA = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
VERSION = re.compile(r"#\s*v\d+")
SKIP = {".git", ".venv", ".lab", ".terraform", "node_modules", "samples"}
LOCAL = {"agentdesk:dev"}  # built on this PC and never pulled


def values(node, key):
    """Every value stored under a key, however the YAML is laid out."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k == key:
                yield v
            yield from values(v, key)
    elif isinstance(node, list):
        for v in node:
            yield from values(v, key)


def image_ok(ref: str) -> bool:
    default = re.fullmatch(r"\$\{\w+:-([^}]+)\}", ref)
    ref = default.group(1) if default else ref
    return ref in LOCAL or bool(DIGEST.search(ref))


def action_problems(text: str) -> list[str]:
    doc, bad = yaml.safe_load(text), []
    for use in values(doc, "uses"):
        if use.startswith("./"):
            continue
        if use.startswith("docker://"):
            if not DIGEST.search(use):
                bad.append(use)
            continue
        noted = any(use in line and VERSION.search(line) for line in text.splitlines())
        if not SHA.match(use) or not noted:
            bad.append(use)
    for job in (doc.get("jobs") or {}).values():
        for c in [job.get("container"), *(job.get("services") or {}).values()]:
            ref = c.get("image", "") if isinstance(c, dict) else c
            if ref is not None and not image_ok(ref):
                bad.append(ref)
    # Images we start by hand in a run step.
    for run in values(doc, "run"):
        if (
            isinstance(run, str)
            and re.search(r"docker (run|pull) ", run)
            and not re.search(r"@sha256:[0-9a-f]{64}\s", run)
        ):
            bad.append(run.strip().splitlines()[0])
    return bad


def dockerfile_problems(text: str) -> list[str]:
    bad, stages = [], set()
    for line in re.sub(r"\\\r?\n", " ", text).splitlines():
        if m := re.match(r"\s*FROM\s+(?:--\S+\s+)*(\S+)(?:\s+AS\s+(\S+))?", line, re.IGNORECASE):
            if m[1] not in stages and m[1] != "scratch" and not DIGEST.search(m[1]):
                bad.append(m[1])
            if m[2]:
                stages.add(m[2])
        for ref in re.findall(r"(?:--from=|\bfrom=)([^\s,]+)", line):
            if ref not in stages and not ref.isdigit() and not DIGEST.search(ref):
                bad.append(ref)
        if (m := re.match(r"#\s*syntax\s*=\s*(\S+)", line)) and not DIGEST.search(m[1]):
            bad.append(m[1])
    return bad


def yaml_problems(text: str) -> list[str]:
    refs = [i for d in yaml.safe_load_all(text) for i in values(d, "image")]
    return [i for i in refs if isinstance(i, str) and not image_ok(i)]


def check(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    if path.name.startswith("Dockerfile") or path.name.endswith(".Dockerfile"):
        return dockerfile_problems(text)
    if ".github" in path.parts:
        return action_problems(text)
    return yaml_problems(text)


def files(root: Path):
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if not p.is_file() or SKIP & set(rel.parts):
            continue
        in_scope = rel.parts[0] in (".github", "deploy") or "compose" in p.name
        if "Dockerfile" in p.name or (p.suffix in (".yaml", ".yml") and in_scope):
            yield p


def main():
    from .scan import IMAGES

    bad = [f"{p.relative_to(ROOT)}: {b}" for p in files(ROOT) for b in check(p)]
    bad += [f"ci/scan.py: {i}" for i in IMAGES.values() if not DIGEST.search(i)]
    print("\n".join(f"NOT PINNED {b}" for b in bad) or "every action and image is pinned")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
