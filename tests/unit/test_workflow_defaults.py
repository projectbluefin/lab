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
