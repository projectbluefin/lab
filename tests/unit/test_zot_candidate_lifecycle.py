import json
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]
ZOT_PATH = ROOT / "clusters/exo-prime/infra/zot-local.yaml"
WORKFLOW_PATH = ROOT / "clusters/exo-prime/workflow-templates/zot-candidate-lifecycle.yaml"


def load_yaml(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def template_named(workflow, name):
    return next(template for template in workflow["spec"]["templates"] if template["name"] == name)


def test_zot_enforces_auth_and_config_mount():
    manifests = [d for d in yaml.safe_load_all(ZOT_PATH.read_text(encoding="utf-8")) if d]
    config_map = next(d for d in manifests if d["kind"] == "ConfigMap")
    deployment = next(d for d in manifests if d["kind"] == "Deployment")
    active = json.loads(config_map["data"]["config.json"])
    container = deployment["spec"]["template"]["spec"]["containers"][0]
    config_mount = next(mount for mount in container["volumeMounts"] if mount["name"] == "config")

    assert config_mount["subPath"] == "config.json"
    assert "auth" in active["http"]
    policy = active["http"]["accessControl"]["repositories"]["**"]
    assert policy["anonymousPolicy"] == ["read"]
    assert policy["defaultPolicy"] == ["read"]


def test_zot_retention_is_bounded_and_preserves_testing():
    manifests = [d for d in yaml.safe_load_all(ZOT_PATH.read_text(encoding="utf-8")) if d]
    config_map = next(d for d in manifests if d["kind"] == "ConfigMap")
    config = json.loads(config_map["data"]["config.json"])
    storage = config["storage"]
    policy = storage["retention"]["policies"][0]

    assert storage["gc"] is True
    assert storage["gcInterval"] == "24h"
    assert storage["retention"]["dryRun"] is False
    assert "dakota" in policy["repositories"]
    assert "dakota-nvidia" in policy["repositories"]
    assert policy["keepTags"][0] == {"patterns": ["^testing$"]}
    assert policy["keepTags"][1]["mostRecentlyPushedCount"] == 10
    assert policy["keepTags"][2]["mostRecentlyPushedCount"] == 10


def test_candidate_lifecycle_enforces_preflight_and_digest_promotion():
    workflow = load_yaml(WORKFLOW_PATH)
    preflight = template_named(workflow, "candidate-preflight")
    promotion = template_named(workflow, "promote-candidate")
    entrypoint = template_named(workflow, "promote")
    preflight_source = preflight["script"]["source"]
    promotion_source = promotion["script"]["source"]

    assert "candidate-([0-9a-f]{40}|[0-9a-f]{64})" in preflight_source
    assert "immutable candidate already exists" in preflight_source
    assert "MIN_FREE_BYTES" in preflight_source
    assert "MIN_FREE_PERCENT" in preflight_source
    assert preflight["volumes"][0]["name"] == "registry-data"
    assert preflight["script"]["volumeMounts"][0]["readOnly"] is True
    assert preflight["script"]["image"].startswith(
        "ghcr.io/oras-project/oras:v1.2.3@sha256:"
    )
    assert "if ((" not in preflight_source

    assert '"${SUBJECT}" > /work/pullback-manifest.json' in promotion_source
    assert 'PULLBACK_DIGEST="sha256:$(sha256sum' in promotion_source
    assert '"${TESTING_REF}"' in promotion_source
    assert 'if [ "${TESTING_DIGEST}" != "${EXPECTED_DIGEST}" ]' in promotion_source
    assert "/bin/oras attach" in promotion_source
    assert "/bin/oras discover" in promotion_source
    assert promotion["script"]["image"].startswith(
        "ghcr.io/oras-project/oras:v1.2.3@sha256:"
    )
    assert "application/vnd.projectbluefin.lab.promotion-evidence.v1+json" in str(
        workflow["metadata"]["annotations"]
    )
    assert "set -x" not in promotion_source
    assert "set -eux" not in promotion_source
    assert workflow["spec"]["entrypoint"] == "promote"
    assert entrypoint["dag"]["tasks"][0]["template"] == "promote-candidate"


def test_writer_credentials_are_optional_contracts_not_committed_secrets():
    workflow = load_yaml(WORKFLOW_PATH)
    promotion = template_named(workflow, "promote-candidate")
    secret = next(volume["secret"] for volume in promotion["volumes"] if volume["name"] == "zot-auth")

    assert secret["secretName"] == "zot-writer-auth"
    assert secret["optional"] is True
    assert secret["items"] == [{"key": "auth.json", "path": "config.json"}]

    committed = []
    for path in (ROOT / "clusters/exo-prime").rglob("*.yaml"):
        for manifest in yaml.safe_load_all(path.read_text(encoding="utf-8")):
            if isinstance(manifest, dict) and manifest.get("kind") == "Secret":
                if manifest.get("metadata", {}).get("name") in {"zot-auth", "zot-writer-auth"}:
                    committed.append(path.name)
    assert not committed
