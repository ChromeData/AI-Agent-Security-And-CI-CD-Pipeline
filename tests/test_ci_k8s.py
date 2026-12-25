"""Builds both environments with kubectl, offline, and reads what would really be applied."""

import copy
import shutil
import subprocess

import pytest
import yaml

from ci.pins import DIGEST, ROOT, values

if not shutil.which("kubectl"):
    pytest.fail("kubectl is needed for these tests", pytrace=False)


def load(path):
    return list(yaml.safe_load_all((ROOT / path).read_text(encoding="utf-8")))


@pytest.fixture(scope="module", params=["staging", "production"])
def env(request):
    cmd = ["kubectl", "kustomize", str(ROOT / "deploy/k8s/overlays" / request.param)]
    out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return request.param, list(yaml.safe_load_all(out))


def of(docs, *kinds):
    return {d["metadata"]["name"]: d for d in docs if d["kind"] in kinds}


def pod_problems(w) -> list[str]:
    spec, bad = w["spec"]["template"]["spec"], []
    if spec.get("automountServiceAccountToken") is not False or "serviceAccountName" in spec:
        bad.append("holds a key to the cluster")
    if (
        spec.get("hostNetwork")
        or spec.get("hostPID")
        or any("hostPath" in v for v in spec.get("volumes", []))
    ):
        bad.append("reaches the host")
    pod = spec.get("securityContext", {})
    if not pod.get("runAsNonRoot") or pod.get("seccompProfile") != {"type": "RuntimeDefault"}:
        bad.append("may run as root")
    for c in spec["containers"]:
        s = c.get("securityContext", {})
        if s.get("allowPrivilegeEscalation") is not False or s.get("capabilities") != {"drop": ["ALL"]}:
            bad.append("has extra rights")
        if s.get("readOnlyRootFilesystem") is not True:
            bad.append("can change its own files")
        if not DIGEST.search(c["image"]):
            bad.append("image is not one exact build")
        if any(x in str(c.get("env")).upper() for x in ("AWS_", "AZURE_", "GOOGLE_", "GITHUB_TOKEN")):
            bad.append("holds a cloud key")
    return bad


def test_every_pod_is_locked_down(env):
    pods = of(env[1], "Deployment", "Rollout", "StatefulSet", "DaemonSet", "Job")
    assert len(pods) == 11 and {n: pod_problems(p) for n, p in pods.items() if pod_problems(p)} == {}


def test_git_says_how_many_copies_run(env):
    """Without the number in Git, turning a service off by hand doesn't count as a change, so it stays off."""
    assert [n for n, d in of(env[1], "Deployment", "Rollout").items() if not d["spec"].get("replicas")] == []


def test_a_loose_pod_is_noticed(env):
    good = of(env[1], "Rollout")["agent"]
    for path, value in [
        (("automountServiceAccountToken",), True), (("hostNetwork",), True), (("securityContext", "runAsNonRoot"), False),
        (("containers", 0, "image"), "agentdesk:latest"), (("containers", 0, "securityContext"), {}),
        (("containers", 0, "env"), [{"name": "AWS_SECRET_ACCESS_KEY", "value": "x"}]),
    ]:  # fmt: skip
        bad = copy.deepcopy(good)
        spot = bad["spec"]["template"]["spec"]
        for p in path[:-1]:
            spot = spot[p]
        spot[path[-1]] = value
        assert pod_problems(bad), path


def test_it_runs_the_same_services_as_compose(env):
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))["services"]
    # wire breaks things on purpose and grafana draws them. Both are for the PC only.
    ours = {n for n, s in compose.items() if s.get("command") == [n]} | {"opa", "prometheus"}
    assert set(of(env[1], "Deployment", "Rollout")) == ours


def test_each_service_gets_only_the_keys_compose_gives_it(env):
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))["services"]
    for name, w in of(env[1], "Deployment", "Rollout").items():
        got = {k["key"] for k in values(w, "secretKeyRef")}
        want = {k for k in (compose[name].get("environment") or {}) if k.endswith("_KEY")}
        assert got == want, name
    assert list(values(of(env[1], "Rollout")["agent"], "secretKeyRef")) == []


def arrows(docs, app):
    """Everything this app may call, as (name, port)."""
    out = set()
    for p in of(docs, "NetworkPolicy").values():
        picks = p["spec"]["podSelector"].get("matchLabels", {}).get("app", app)
        if picks != app or "Egress" not in p["spec"]["policyTypes"]:
            continue
        for rule in p["spec"].get("egress", []):
            for to in rule.get("to", [{"everything": 1}]):
                labels = to.get("podSelector", {}).get("matchLabels") or {"x": "EVERYTHING"}
                out |= {
                    (next(iter(labels.values())), port["port"]) for port in rule.get("ports", [{"port": 0}])
                }
    return out


def test_the_agent_reaches_only_its_tools_its_model_and_dns(env):
    assert arrows(env[1], "agent") == {("gate", 8000), ("modelgate", 8000), ("kube-dns", 53)}
    everything = {
        "kind": "NetworkPolicy",
        "metadata": {"name": "x"},
        "spec": {"podSelector": {}, "policyTypes": ["Egress"], "egress": [{}]},
    }
    assert ("EVERYTHING", 0) in arrows([*env[1], everything], "agent")


def test_nothing_talks_by_default(env):
    p = of(env[1], "NetworkPolicy")["nothing-by-default"]["spec"]
    assert p == {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]}


def test_every_arrow_out_is_also_let_in(env):
    policies = of(env[1], "NetworkPolicy")
    for app in ("agent", "gate", "approvals", "executor", "desk", "modelgate"):
        for to, port in arrows(env[1], app) - {("kube-dns", 53), ("traefik", 8000)}:
            rule = policies[f"{to}-in"]["spec"]["ingress"][0]
            assert app in [f["podSelector"]["matchLabels"]["app"] for f in rule["from"]] and rule[
                "ports"
            ] == [{"port": port}]


def test_the_rules_come_from_the_one_policy_file(env):
    rules = next(d for n, d in of(env[1], "ConfigMap").items() if n.startswith("desk-rules"))
    assert rules["data"]["desk.rego"] == (ROOT / "policy/desk.rego").read_text(encoding="utf-8")


def test_each_environment_stays_in_its_own_namespace(env):
    name, docs = env
    assert {d["metadata"]["namespace"] for d in docs} == {name}
    other = "production" if name == "staging" else "staging"
    assert f"agent-router.{other}." not in str(docs) and f"agent-router.{name}." in str(docs)


def test_argo_can_only_touch_the_two_namespaces(env):
    project = load("deploy/k8s/argocd/project.yaml")[0]["spec"]
    assert {d["namespace"] for d in project["destinations"]} == {"staging", "production"}
    assert project["clusterResourceWhitelist"] == [] and "*" not in str(project)
    allowed = {(k["group"], k["kind"]) for k in project["namespaceResourceWhitelist"]}
    used = {(d["apiVersion"].rpartition("/")[0], d["kind"]) for d in env[1]}
    assert used == allowed, "Argo CD may do more, or less, than the lab needs"
    apps = load("deploy/k8s/argocd/apps.yaml")
    assert {(a["spec"]["project"], a["spec"]["source"]["repoURL"]) for a in apps} == {
        ("contoso-ai-lab", project["sourceRepos"][0])
    }
    assert all(a["spec"]["syncPolicy"]["automated"]["selfHeal"] for a in apps)


def test_a_fix_never_waits_behind_a_broken_release():
    apps = [d for d in load("deploy/k8s/argocd/apps.yaml") if d["kind"] == "Application"]
    assert len(apps) == 2 and all(a["spec"]["syncPolicy"]["retry"]["refresh"] is True for a in apps)


def test_namespaces_enforce_pod_rules_and_the_image_check():
    for ns in load("deploy/k8s/cluster/namespaces.yaml"):
        labels = ns["metadata"]["labels"]
        assert (
            labels["pod-security.kubernetes.io/enforce"] == "restricted"
            and labels["policy.sigstore.dev/include"] == "true"
        )


def test_only_our_release_workflow_can_sign_an_image_in(env):
    ours, tools, config = load("policy/admission/images.yaml")
    who = ours["spec"]["authorities"]
    assert len(who) == 1 and len(who[0]["keyless"]["identities"]) == 1
    assert set(who[0]["keyless"]["identities"][0]) == {"issuer", "subject"}, "no patterns, only exact names"
    assert who[0]["attestations"][0]["predicateType"] == "https://slsa.dev/provenance/v1"
    assert config["data"] == {"no-match-policy": "deny"}
    listed = {i["glob"].removeprefix("index.docker.io/") for i in tools["spec"]["images"]}
    assert "*" not in str(listed)
    running = {
        i for d in env[1] for i in values(d, "image") if "@" in i and not i.startswith("ghcr.io/chromedata/")
    }
    assert listed == {i.split(":")[0].split("@")[0] + "@" + i.split("@")[1] for i in running}
