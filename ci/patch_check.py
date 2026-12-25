"""Decide if a patch written by the AI may become a pull request. No AI runs here.

Git applies the patch to a throwaway index and reports what really changed, so a patch can't hide a
file name from us with odd formatting. Only listed folders are allowed, and only edits or new plain files.
"""

import fnmatch
import os
import subprocess
import sys
import tempfile
from pathlib import Path

MAX_BYTES, MAX_FILES = 50_000, 10
ALLOWED = ("agentdesk/*.py", "tests/*.py", "apps/second-app/*.go", "sim/*.py", "monitoring/*")
# Allowed folders still hold files the AI may never touch: the controls, and the tests that prove them.
BLOCKED = (
    "agentdesk/gate.py", "agentdesk/approvals.py", "agentdesk/executor.py", "agentdesk/identity.py",
    "agentdesk/tokens.py", "agentdesk/modelgate.py", "tests/test_ci_*", "tests/test_controls.py",
    "tests/test_attacks.py", "tests/conftest.py",
)  # fmt: skip


def git(*args, cwd, env=None) -> bytes:
    return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, check=True).stdout


def file_problem(path: str, mode: str, status: str) -> str | None:
    clean = path.lower()
    if status not in ("A", "M"):
        return f"{path}: only edits and new files are allowed, not {status}"
    if mode != "100644":
        return f"{path}: must be a plain file, not mode {mode}"
    if not path.isascii() or not path.isprintable() or ".." in path.split("/"):
        return f"{path!r}: odd file name"
    # fnmatch lets * cross folders, so a name starting with a dot anywhere is refused here too.
    if any(part.startswith(".") for part in clean.split("/")):
        return f"{path}: hidden files and workflow files are off limits"
    if any(fnmatch.fnmatchcase(clean, b) for b in BLOCKED):
        return f"{path}: this file is a control or a control's test"
    if not any(fnmatch.fnmatchcase(path, a) for a in ALLOWED):
        return f"{path}: not on the list of files the AI may change"
    return None


def problems(patch: Path, repo: Path) -> list[str]:
    size = patch.stat().st_size
    if size == 0 or size > MAX_BYTES:
        return [f"the patch is {size} bytes, it must be 1 to {MAX_BYTES}"]
    with tempfile.TemporaryDirectory() as d:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(d, "index"))}
        try:
            git("read-tree", "HEAD", cwd=repo, env=env)
            git("apply", "--cached", str(patch.resolve()), cwd=repo, env=env)
        except subprocess.CalledProcessError as e:
            return [f"the patch does not apply: {e.stderr.decode(errors='replace').strip()[:300]}"]
        raw = git("diff-index", "--cached", "--raw", "--no-renames", "-z", "HEAD", cwd=repo, env=env)
    parts = raw.decode("utf-8", "backslashreplace").split("\0")[:-1]
    rows = list(zip(parts[::2], parts[1::2], strict=True))
    if not rows:
        return ["the patch changes nothing"]
    bad = [f"{len(rows)} files, {MAX_FILES} at most"] if len(rows) > MAX_FILES else []
    for info, path in rows:
        _, mode, _, _, status = info.split()
        if p := file_problem(path, mode, status):
            bad.append(p)
    return bad


def main():
    bad = problems(Path(sys.argv[1]), Path.cwd())
    print("\n".join(f"REJECTED {b!s}" for b in bad) or "the patch only touches files the AI may change")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
