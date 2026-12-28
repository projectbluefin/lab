import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
BUILDBARN_HOST = "frontend.buildbarn.svc.cluster.local:8980"
BUILDGRID_HOST = "controller.buildgrid.svc.cluster.local:50051"


def host(url):
    return url.split("://", 1)[1]


def infra_docs(name):
    return [d for d in yaml.safe_load_all((ROOT / "clusters/exo-prime/infra" / name).read_text(encoding="utf-8")) if d]


def find_doc(docs, kind, name):
    return next(d for d in docs if d["kind"] == kind and d["metadata"]["name"] == name)


class _Tagged(yaml.SafeLoader):
    """Load BuildGrid's !tagged config into plain dicts."""


_Tagged.add_multi_constructor("!", lambda loader, _tag, node: loader.construct_mapping(node, deep=True))


def _load_buildgrid_yaml(raw):
    # Template placeholders like ${PG_PASSWORD} remain plain strings in YAML.
    return yaml.load(raw, Loader=_Tagged)


def test_execution_and_storage_share_one_cas():
    data = find_doc(infra_docs("buildstream-remote-cache-config.yaml"), "ConfigMap", "buildstream-remote-cache")["data"]
    remote = yaml.safe_load(data["remote-execution.conf"])["remote-execution"]
    assert host(remote["execution-service"]["url"]) == BUILDGRID_HOST
    assert host(remote["action-cache-service"]["url"]) == BUILDBARN_HOST
    assert "storage-service" not in remote
    cache = yaml.safe_load(data["dakota-buildstream.conf"])["cache"]
    assert host(cache["storage-service"]["url"]) == BUILDBARN_HOST

    bg_docs = infra_docs("buildgrid.yaml")
    bg_cfg = find_doc(bg_docs, "ConfigMap", "buildgrid-config")["data"]
    controller = _load_buildgrid_yaml(bg_cfg["controller.yml.tmpl"])
    assert [host(s["url"]) for s in controller["storages"] if "url" in s] == [BUILDBARN_HOST]
    assert [host(c["url"]) for c in controller["caches"] if "url" in c] == [BUILDBARN_HOST]

    cas_front = _load_buildgrid_yaml(find_doc(bg_docs, "ConfigMap", "buildgrid-cas-config")["data"]["cas.yml"])
    assert [host(s["url"]) for s in cas_front["storages"] if "url" in s] == [BUILDBARN_HOST]

    worker_doc = next(d for d in bg_docs if d["kind"] in ("DaemonSet", "StatefulSet") and d["metadata"]["name"] == "worker")
    worker = worker_doc["spec"]["template"]["spec"]["containers"][0]
    env = {e["name"]: e.get("value") for e in worker["env"]}
    assert host(env["CAS_URL"]) == "cas.buildgrid.svc.cluster.local:50051"
    assert host(env["BUILDBARN_URL"]) == BUILDBARN_HOST
    assert host(env["BUILDGRID_URL"]) == BUILDGRID_HOST
    assert host(env["BOTS_URL"]) == "bots.buildgrid.svc.cluster.local:50051"


def test_scheduler_accepts_every_platform_key_buildstream_sends():
    bg_cfg = find_doc(infra_docs("buildgrid.yaml"), "ConfigMap", "buildgrid-config")["data"]
    controller = _load_buildgrid_yaml(bg_cfg["controller.yml.tmpl"])
    props = controller["schedulers"][0]["property-set"]
    known = set(props["match-property-keys"]) | set(props["wildcard-property-keys"])
    assert {"OSFamily", "ISA", "unixUID", "unixGID", "network", "remoteApisSocketPath", "chrootRootDigest"} <= known


def test_controller_and_bots_share_one_scheduler():
    data = find_doc(infra_docs("buildgrid.yaml"), "ConfigMap", "buildgrid-config")["data"]
    controller = _load_buildgrid_yaml(data["controller.yml.tmpl"])
    bots = _load_buildgrid_yaml(data["bots.yml.tmpl"])
    for key in ("storages", "caches"):
        assert controller[key] == bots[key]
    assert "assigners" in controller["schedulers"][0]
    assert "assigners" not in bots["schedulers"][0]
    strip = lambda schedulers: [
        {k: v for k, v in s.items() if k not in {"sql", "assigners"}} for s in schedulers
    ]
    assert strip(controller["schedulers"]) == strip(bots["schedulers"])
    assert controller["connections"][0]["connection-string"] == bots["connections"][0]["connection-string"]


def test_element_builds_cannot_starve_their_own_compiles():
    data = find_doc(infra_docs("buildstream-remote-cache-config.yaml"), "ConfigMap", "buildstream-remote-cache")["data"]
    builders = yaml.safe_load(data["dakota-buildstream.conf"])["scheduler"]["builders"]
    bg_docs = infra_docs("buildgrid.yaml")
    worker_doc = next(d for d in bg_docs if d["kind"] in ("DaemonSet", "StatefulSet") and d["metadata"]["name"] == "worker")
    worker = worker_doc["spec"]["template"]["spec"]["containers"][0]
    slots = int({e["name"]: e.get("value") for e in worker["env"]}["CONCURRENT_JOBS"])
    lanes = int(infra_docs("workflow-semaphores.yaml")[0]["data"]["bst-build"])
    assert lanes * builders < slots


EXECUTE_RPCS_PER_LANE = 1860


def test_controller_accepts_every_lane_execute_stream():
    bg_cfg = find_doc(infra_docs("buildgrid.yaml"), "ConfigMap", "buildgrid-config")["data"]
    controller = _load_buildgrid_yaml(bg_cfg["controller.yml.tmpl"])
    lanes = int(infra_docs("workflow-semaphores.yaml")[0]["data"]["bst-build"])
    assert controller["thread-pool-size"] >= controller["maximum-concurrent-rpcs"]
    assert controller["maximum-concurrent-rpcs"] >= lanes * EXECUTE_RPCS_PER_LANE


def test_buildstream_config_tuned_for_fast_builds():
    data = find_doc(infra_docs("buildstream-remote-cache-config.yaml"), "ConfigMap", "buildstream-remote-cache")["data"]
    cfg = yaml.safe_load(data["dakota-buildstream.conf"])
    remote = yaml.safe_load(data["remote-execution.conf"])["remote-execution"]

    assert cfg["cache"]["cache-buildtrees"] == "never"
    assert cfg["artifacts"]["override-project-caches"] is True
    assert cfg["source-caches"]["override-project-caches"] is True
    assert cfg["scheduler"]["fetchers"] >= 16
    assert cfg["scheduler"]["pushers"] >= 8

    # Lab source-cache servers must stay last (BuildStream SourceCache.pull overwrites earlier hits).
    src_servers = cfg["source-caches"]["servers"]
    assert src_servers[-2]["url"] == "grpc://bb-remote-asset.buildbarn.svc.cluster.local:8984"
    assert src_servers[-1]["url"] == f"grpc://{BUILDBARN_HOST}"

    # Buildbarn uses Go gRPC default 5m keepalive EnforcementPolicy.MinTime.
    buildbarn_entries = [
        *cfg["artifacts"]["servers"],
        *cfg["source-caches"]["servers"],
        cfg["cache"]["storage-service"],
        remote["action-cache-service"],
    ]
    for entry in buildbarn_entries:
        if "buildbarn" in entry["url"]:
            assert entry["connection-config"]["keepalive-time"] >= 300


def test_bst_build_re_uses_config_fetchers_and_hardlink_checkout():
    raw = (ROOT / "clusters/exo-prime/workflow-templates/bst-build-re.yaml").read_text(encoding="utf-8")
    assert "--fetchers" not in raw
    assert "--hardlinks" in raw
    doc = yaml.safe_load(raw)
    tmpl = next(t for t in doc["spec"]["templates"] if t["name"] == "build")
    publish = next(c for c in tmpl["containerSet"]["containers"] if c["name"] == "publish")
    assert publish["securityContext"]["runAsUser"] == 0


def test_bst_build_re_upstream_cache_heredoc_renders_valid_yaml(tmp_path):
    data = find_doc(infra_docs("buildstream-remote-cache-config.yaml"), "ConfigMap", "buildstream-remote-cache")["data"]
    doc = yaml.safe_load((ROOT / "clusters/exo-prime/workflow-templates/bst-build-re.yaml").read_text(encoding="utf-8"))
    tmpl = next(t for t in doc["spec"]["templates"] if t["name"] == "build")
    main_args = next(c for c in tmpl["containerSet"]["containers"] if c["name"] == "main")["args"][0]

    match = re.search(
        r'(if \[\[ -n "\$\{UPSTREAM_CACHE\}" \]\]; then.*?^fi)',
        main_args,
        re.S | re.M,
    )
    assert match, "expected UPSTREAM_CACHE block in bst-build-re.yaml"

    block = match.group(1)
    out = tmp_path / "bst.conf"
    out.write_text(data["dakota-buildstream.conf"] + "\nprojects:\n  bluefin:\n", encoding="utf-8")
    subprocess.run(
        ["bash", "-euo", "pipefail", "-c", f'BST_CONF="{out}"\nUPSTREAM_CACHE="https://cache.projectbluefin.io:11001"\n{block}'],
        check=True,
    )

    rendered = yaml.safe_load(out.read_text(encoding="utf-8"))
    proj = rendered["projects"]["bluefin"]
    assert proj["artifacts"]["override-project-caches"] is True
    assert proj["source-caches"]["override-project-caches"] is True
    assert proj["source-caches"]["servers"][-2]["url"] == "grpc://bb-remote-asset.buildbarn.svc.cluster.local:8984"
    assert proj["source-caches"]["servers"][-1]["url"] == f"grpc://{BUILDBARN_HOST}"
    for entry in [*proj["artifacts"]["servers"], *proj["source-caches"]["servers"]]:
        if "buildbarn" in entry["url"]:
            assert entry["connection-config"]["keepalive-time"] >= 300


def test_dakota_pipeline_uses_upstream_cache_and_two_wave_variants():
    doc = yaml.safe_load((ROOT / "clusters/exo-prime/workflow-templates/dakota-build-pipeline.yaml").read_text(encoding="utf-8"))
    core = next(t for t in doc["spec"]["templates"] if t["name"] == "build-core")
    tasks = {t["name"]: t for t in core["dag"]["tasks"]}

    assert tasks["build-bluefin-nvidia"]["depends"] == "build-bluefin"
    assert tasks["build-bluefin-nvidia-gaming"]["depends"] == "build-bluefin-gaming"
    for name in ("build-bluefin", "build-bluefin-nvidia", "build-bluefin-gaming", "build-bluefin-nvidia-gaming"):
        params = {p["name"]: p["value"] for p in tasks[name]["arguments"]["parameters"]}
        assert params["upstream-cache"] == "https://cache.projectbluefin.io:11001"


def test_buildgrid_worker_and_buildbarn_resources_tuned():
    bg_docs = infra_docs("buildgrid.yaml")
    cas_front = _load_buildgrid_yaml(find_doc(bg_docs, "ConfigMap", "buildgrid-cas-config")["data"]["cas.yml"])
    cas_lru = next(s["cache"]["size"] for s in cas_front["storages"] if "cache" in s)
    assert int(str(cas_lru).rstrip("M")) <= 2048
    assert cas_front["thread-pool-size"] <= 200

    worker_doc = next(d for d in bg_docs if d["kind"] in ("DaemonSet", "StatefulSet") and d["metadata"]["name"] == "worker")
    script = worker_doc["spec"]["template"]["spec"]["containers"][0]["args"][0]
    assert "--protect-session-blobs" not in script
    assert "--preserve-update-bot-session" not in script
    for flag in (
        "ulimit -n 262144",
        "--findmissingblobs-cache-ttl=300",
        "--ac-validation-cache-ttl=300",
    ):
        assert flag in script

    bb_docs = infra_docs("buildbarn.yaml")
    storage = find_doc(bb_docs, "StatefulSet", "storage")["spec"]["template"]["spec"]["containers"][0]
    frontend = find_doc(bb_docs, "Deployment", "frontend")["spec"]["template"]["spec"]["containers"][0]
    remote_asset = find_doc(bb_docs, "Deployment", "bb-remote-asset")

    assert int(storage["resources"]["limits"]["cpu"]) >= 4
    assert int(frontend["resources"]["limits"]["cpu"]) >= 4
    assert remote_asset["spec"]["replicas"] >= 2
