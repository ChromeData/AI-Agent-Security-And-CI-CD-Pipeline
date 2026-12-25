"""The pipeline's own small checks. Each gets something it must refuse."""

from datetime import date

import pytest

from ci import changed, exceptions, gate, pins

SHA, DIGEST = "a" * 40, "sha256:" + "b" * 64


def needs(**results):
    out = {j: {"result": "success"} for j in gate.JOBS} | {j: {"result": r} for j, r in results.items()}
    return out | {"changes": {"result": results.get("changes", "success"), "outputs": dict.fromkeys(changed.AREAS, "true")}}  # fmt: skip


def test_gate_passes_when_everything_passed():
    assert gate.problems(needs(), True) == []


@pytest.mark.parametrize("job", gate.JOBS)
@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_gate_fails_if_any_needed_job_did_not_pass(job, result):
    assert gate.problems(needs(**{job: result}), True)


def test_gate_allows_a_skip_only_when_the_change_did_not_need_the_job():
    n = needs(go="skipped", codeql="skipped")
    n["changes"]["outputs"]["go"] = "false"
    assert gate.problems(n, False) == []
    n["go"]["result"] = "failure"
    assert gate.problems(n, False)
    n["go"]["result"], n["changes"]["outputs"] = "skipped", {}
    assert gate.problems(n, False), "no answer about what changed must count as needed"


def test_the_cloud_preview_may_only_be_skipped_when_it_could_not_run():
    n = needs(**{"cloud-plan": "skipped"})
    assert gate.problems(n, True, cloud=True)
    assert gate.problems(n, True, cloud=False) == []
    n["changes"]["outputs"]["terraform"] = "false"
    assert gate.problems(n, True, cloud=True) == []
    n["cloud-plan"]["result"] = "failure"
    assert gate.problems(n, True, cloud=False)


def test_gate_notices_a_job_it_does_not_know():
    n = needs()
    assert gate.problems({**n, "new-job": {"result": "success"}}, True)
    del n["tests"]
    assert gate.problems(n, True)


def test_only_touched_parts_run():
    assert changed.areas(["apps/second-app/main.go"]) == {"go"}
    assert changed.areas(["docs/a.md"]) == set()
    assert "image" in changed.areas(["agentdesk/gate.py"])
    for everything in ("ci/gate.py", ".github/workflows/check.yml", "brand-new-folder/x"):
        assert changed.areas(["docs/a.md", everything]) == set(changed.AREAS)
    assert changed.changed("") is None and changed.changed("0" * 40) is None
    assert changed.changed("not-a-commit") is None


@pytest.mark.parametrize(
    "use",
    ["actions/checkout@v7", "actions/checkout@main", f"actions/checkout@{SHA[:12]}", "docker://alpine:3"],
)
def test_loose_actions_are_refused(use):
    assert pins.action_problems(f"jobs: {{a: {{steps: [{{uses: {use}}}]}}}} # v7") == [use]


def test_action_pins():
    line = f"jobs:\n  a:\n    steps:\n      - uses: actions/checkout@{SHA}"
    assert pins.action_problems(line), "a commit with no version note is unreadable"
    assert pins.action_problems(line + " # v7.0.1") == []
    assert pins.action_problems("jobs: {a: {container: node:22}}") == ["node:22"]
    assert pins.action_problems("jobs: {a: {services: {db: {image: postgres}}}}") == ["postgres"]
    assert pins.action_problems("jobs: {a: {steps: [{run: docker run --rm alpine true}]}}")


def test_image_pins():
    assert pins.dockerfile_problems("FROM python:3.14-slim") == ["python:3.14-slim"]
    assert pins.dockerfile_problems(f"FROM a@{DIGEST} AS build\nFROM build\nCOPY --from=build /a /a") == []
    assert pins.dockerfile_problems(f"FROM a@{DIGEST}\nCOPY --from=ghcr.io/x/uv:1 /uv /uv") == [
        "ghcr.io/x/uv:1"
    ]
    assert pins.dockerfile_problems(f"FROM a@{DIGEST}\nRUN --mount=type=bind,from=x:1 ls") == ["x:1"]
    assert pins.yaml_problems("services: {a: {image: 'nginx:1'}}") == ["nginx:1"]
    assert pins.yaml_problems(f"services: {{a: {{image: 'nginx:1@{DIGEST}'}}}}") == []


def test_everything_in_this_repo_is_pinned():
    found = list(pins.files(pins.ROOT))
    assert {"Dockerfile", "compose.yaml", "check.yml", "tools.yaml"} <= {p.name for p in found}
    assert [(p.name, b) for p in found for b in pins.check(p)] == []


def test_exceptions_need_an_owner_and_an_end_date():
    today = date(2026, 12, 24)
    good = {"id": "CVE-2026-1234", "owner": "ChromeData", "reason": "no fix yet", "ends": date(2027, 1, 20)}
    assert exceptions.problems([good], today) == []
    for change in ({"owner": ""}, {"reason": None}, {"ends": date(2026, 12, 23)}, {"ends": None},
                   {"ends": date(2027, 12, 1)}, {"id": "CVE-*"}, {"id": "CVE-2026-1234\nCVE-2026-9999"}):  # fmt: skip
        assert exceptions.problems([{**good, **change}], today), change
