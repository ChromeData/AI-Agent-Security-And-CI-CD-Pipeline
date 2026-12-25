import re

import pytest

from ci.pins import ROOT
from scripts import cluster


def test_a_changed_download_is_refused(monkeypatch, tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("not the real file")
    with pytest.raises(SystemExit, match="pinned fingerprint"):
        cluster.fetch(tmp_path / "out.yaml", bad.as_uri(), "0" * 64)
    assert not (tmp_path / "out.yaml").exists()


def test_every_download_has_a_fingerprint():
    want = [w for _, w in cluster.K3D.values()]
    want += [
        cluster.ARGOCD[1],
        cluster.ROLLOUTS[1],
        cluster.POLICY_CONTROLLER,
        cluster.HELM.split("sha256:")[1],
    ]
    assert all(re.fullmatch(r"[0-9a-f]{64}", w) for w in want)


def test_it_never_touches_your_own_kubectl_settings():
    text = (ROOT / "scripts/cluster.py").read_text(encoding="utf-8")
    assert "--kubeconfig-update-default=false" in text and "--kubeconfig-switch-context=false" in text
    assert cluster.ENV["KUBECONFIG"].endswith("kube.yaml") and ".lab" in cluster.ENV["KUBECONFIG"]
