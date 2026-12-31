"""Audit invariants for Gen-2 clusters/exo-prime/ manifests."""

import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
EXO_PRIME = ROOT / "clusters/exo-prime"
INTERNAL_REGISTRIES = {"192.168.1.248:5000", "192.168.1.249:5000", "localhost"}


def _docs(rel_path: str):
    return [
        doc
        for doc in yaml.safe_load_all((EXO_PRIME / rel_path).read_text(encoding="utf-8"))
        if isinstance(doc, dict)
    ]


def test_cluster_tuning_preserves_part_of_labels():
    docs = _docs("infra/cluster-tuning.yaml")
    argocd_cm = next(d for d in docs if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "argocd-cm")
    cilium_cm = next(d for d in docs if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "cilium-config")

    assert argocd_cm["metadata"].get("labels", {}).get("app.kubernetes.io/part-of") == "argocd"
    assert cilium_cm["metadata"].get("labels", {}).get("app.kubernetes.io/part-of") == "cilium"


def test_zot_local_retention_covers_dakota_variants_and_catch_all():
    docs = _docs("infra/zot-local.yaml")
    config_map = next(d for d in docs if d["kind"] == "ConfigMap")
    config = json.loads(config_map["data"]["config.json"])
    covered = {
        repo
        for policy in config["storage"]["retention"]["policies"]
        for repo in policy.get("repositories", [])
    }

    assert {"dakota-gaming", "dakota-nvidia-gaming", "**"} <= covered, covered


def test_os_update_cache_does_not_pin_latest_releases_for_30d():
    text = (EXO_PRIME / "infra/os-update-cache.yaml").read_text(encoding="utf-8")
    match = re.search(r"location\s*~\s*\^/releases/latest/download/\(\.\+\)\$\s*\{([^}]*)\}", text, re.S)
    assert match, "expected /releases/latest/download/ location block"
    assert "30d" not in match.group(1), "mutable /releases/latest/download/ must not cache for 30d"


def test_os_update_cache_testing_tag_short_caches_sha256sums_before_artifacts():
    text = (EXO_PRIME / "infra/os-update-cache.yaml").read_text(encoding="utf-8")
    sha_match = re.search(
        r"location\s*~\s*\^/releases/download/testing/\(SHA256SUMS\(\\\.gpg\)\?\)\$\s*\{([^}]*)\}",
        text,
        re.S,
    )
    art_match = re.search(
        r"location\s*~\s*\^/releases/download/testing/\(\.\+\)\$\s*\{([^}]*)\}",
        text,
        re.S,
    )
    assert sha_match, "expected /releases/download/testing/(SHA256SUMS(.gpg)?) location block"
    assert art_match, "expected /releases/download/testing/(.+) location block"
    assert sha_match.start() < art_match.start(), "SHA256SUMS location must precede artifact catch-all"
    assert "30d" not in sha_match.group(1), "mutable testing SHA256SUMS must not cache for 30d"
    assert "@follow_redirect_short" in sha_match.group(1)
    assert "30d" in art_match.group(1), "versioned testing artifacts should cache for 30d"


def test_buildgrid_worker_purges_cas_tmp_on_startup():
    docs = _docs("infra/buildgrid.yaml")
    worker = next(d for d in docs if d["kind"] == "StatefulSet" and d["metadata"]["name"] == "worker")
    args0 = worker["spec"]["template"]["spec"]["containers"][0]["args"][0]
    purge = "rm -rf /var/lib/buildbox/casd/cas/tmp/*"
    assert purge in args0, f"expected {purge!r} in buildgrid worker startup script"
    assert args0.index(purge) < args0.index("buildbox-casd"), "cas/tmp purge must run before buildbox-casd starts"


def test_bst_build_re_does_not_use_default_argo_service_account():
    doc = _docs("workflow-templates/bst-build-re.yaml")[0]
    build_tmpl = next(t for t in doc["spec"]["templates"] if t["name"] == "build")
    sa = build_tmpl.get("serviceAccountName")
    assert sa and sa != "argo", f"bst-build-re build template must use a scoped SA, got {sa!r}"


def test_no_external_floating_latest_tags():
    offenders = []
    image_re = re.compile(r"^\s*(?:-\s+)?image:\s*(?:&\S+\s+)?(.+)$")
    for path in sorted(EXO_PRIME.rglob("*.yaml")):
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "tag-lint-ignore" in line:
                continue
            m = image_re.match(line)
            if not m:
                continue
            raw = m.group(1).strip()
            if raw.startswith(("#", "*")):
                continue
            imgref = raw.split()[0].strip("\"'")
            if "{{" in imgref or "}}" in imgref or "@sha256:" in imgref:
                continue
            registry = imgref.split("/", 1)[0]
            if registry in INTERNAL_REGISTRIES:
                continue
            if re.search(r":(latest|latest-dev)$", imgref):
                offenders.append(f"{path.relative_to(ROOT)}:{lineno}: {imgref}")

    assert not offenders, "External floating :latest/:latest-dev tags found:\n" + "\n".join(offenders)


def test_workflow_templates_comply_with_admission_hostpath_guardrails():
    allowed = {
        "/dev/fuse": "CharDevice",
        "/dev/kvm": "CharDevice",
        "/run/udev": "Directory",
    }
    offenders = []
    for path in sorted((EXO_PRIME / "workflow-templates").glob("*.yaml")):
        for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")):
            if not isinstance(doc, dict):
                continue
            for tmpl in (doc.get("spec") or {}).get("templates") or []:
                for vol in tmpl.get("volumes") or []:
                    hp = vol.get("hostPath")
                    if not hp:
                        continue
                    hp_path = hp.get("path")
                    hp_type = hp.get("type")
                    if hp_path not in allowed or (hp_type and hp_type != allowed[hp_path]):
                        offenders.append(f"{path.name}/{tmpl['name']}/{vol['name']}: {hp}")
    assert not offenders, "Disallowed hostPath volumes in workflow-templates:\n" + "\n".join(offenders)
