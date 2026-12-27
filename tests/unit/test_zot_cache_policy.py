from pathlib import Path

import yaml


def zot_config():
    manifest = next(
        document
        for document in yaml.safe_load_all(Path("clusters/exo-prime/infra/zot-cache.yaml").read_text())
        if document["kind"] == "ConfigMap"
    )
    return yaml.safe_load(manifest["data"]["config.json"])


def sync_registries():
    return zot_config()["extensions"]["sync"]["registries"]


def test_zot_sync_is_on_demand_streaming_and_bounded():
    config = zot_config()
    assert config["http"]["writeTimeout"] == "30m"
    retention_policy = config["storage"]["retention"]["policies"][0]
    assert retention_policy["keepUntagged"] == {
        "mostRecentlyPulledCount": 5,
        "pulledWithin": "720h",
    }

    registries = sync_registries()
    assert registries
    for registry in registries:
        assert registry["onDemand"] is True
        assert registry["stream"] is True
        assert registry["maxConcurrentStreams"] == 32
        assert registry["manifestCheckInterval"] == "1h"
        assert registry["manifestCheckTimeout"] == "10s"
        assert "maxRetries" not in registry
        assert "retryDelay" not in registry


def test_zot_sync_prefixes_are_scoped_to_observed_repositories():
    for registry in sync_registries():
        assert registry["content"]
        assert all(item["prefix"] not in {"*", "**"} for item in registry["content"])
