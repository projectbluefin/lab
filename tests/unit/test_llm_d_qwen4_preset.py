"""Pin the served Qwen4 artifact and its memory-sensitive server flags."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def _manifest(kind):
    with (ROOT / "clusters/exo-prime/infra/llm-d.yaml").open() as manifest:
        return next(doc for doc in yaml.safe_load_all(manifest) if doc["kind"] == kind)


def _presets():
    raw = _manifest("ConfigMap")["data"]["presets.ini"]
    sections, current = {}, None
    for line in raw.splitlines():
        line = line.split(";", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            current = sections.setdefault(line[1:-1], {})
        elif current is not None:
            key, value = line.split("=", 1)
            current[key.strip()] = value.strip()
    return sections


def test_served_model_is_the_unsloth_ud_q4_split():
    worker = _presets()["ornith"]
    assert worker["hf-repo"] == "unsloth/Qwen4-35B-A3B-GGUF"
    assert worker["hf-file"] == "UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf"
    assert worker["ctx-size"] == "262144"


def test_ple_table_is_pinned_to_cpu_and_mapped_lazily():
    shared = _presets()["*"]
    assert shared["load-mode"] == "mmap"
    assert shared["lazy-mode"] == "on"
    assert "per_layer_token_embd=CPU" in shared["override-tensor"].split(",")


def test_mtp_uses_the_embedded_head_with_depth_two():
    worker = _presets()["ornith"]
    assert worker["spec-type"] == "draft-mtp"
    assert worker["spec-draft-n-max"] == "2"
    assert "hf-file-draft" not in worker


def test_catalog_name_and_context_follow_the_preset():
    preset = _presets()["ornith"]
    config_map = next(
        doc
        for doc in yaml.safe_load_all((ROOT / "clusters/exo-prime/infra/contribute.yaml").read_text())
        if doc["kind"] == "ConfigMap"
    )
    catalog = yaml.safe_load(config_map["data"]["models.yml"])
    (model,) = catalog["providers"]["lab-worker"]["models"]
    assert model["id"] == "ornith"
    assert "UD-Q4_K_XL" in model["name"]
    assert str(model["contextWindow"]) == preset["ctx-size"]


def test_launcher_defaults_to_the_reef_registration():
    recipe = (ROOT / "docs/skills/hive-contribute/contribute.just").read_text()
    assert "contributor.tunaos-lab.env" in recipe


def test_model_servers_pin_the_verified_build():
    deployments = {
        doc["metadata"]["name"]: doc
        for doc in yaml.safe_load_all((ROOT / "clusters/exo-prime/infra/llm-d.yaml").read_text())
        if doc["kind"] == "Deployment"
    }
    assert set(deployments) == {"llm-d-exo-0", "llm-d-exo-1"}
    for deployment in deployments.values():
        (container,) = deployment["spec"]["template"]["spec"]["containers"]
        assert container["image"] == "ghcr.io/ggml-org/llama.cpp:server-vulkan@sha256:7b9d34b28eec989a7495b07d865b5268d55087c781453a221d6e818a9b2f9773"
