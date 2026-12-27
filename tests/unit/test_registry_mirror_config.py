import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
BUTANE_DIR = ROOT / "clusters/exo-prime/butane"

EXPECTED_MIRRORS = (
    ("ghcr.io", "ghcr", "https://ghcr.io"),
    ("docker.io", "docker", "https://registry-1.docker.io"),
    ("quay.io", "quay", "https://quay.io"),
    ("registry.fedoraproject.org", "fedora", "https://registry.fedoraproject.org"),
    ("registry.k8s.io", "k8s", "https://registry.k8s.io"),
    ("cgr.dev", "cgr", "https://cgr.dev"),
    ("public.ecr.aws", "ecr", "https://public.ecr.aws"),
    ("lscr.io", "lscr", "https://lscr.io"),
)


def _hosts_toml_by_path(node: str) -> dict[str, str]:
    doc = yaml.safe_load((BUTANE_DIR / f"{node}.bu").read_text(encoding="utf-8"))
    return {
        entry["path"]: entry["contents"]["inline"]
        for entry in doc["storage"]["files"]
        if entry["path"].startswith("/etc/containerd/certs.d/")
    }


def test_registry_mirrors_prefer_zot_cache_and_fall_back_upstream():
    for node in ("exo-prime", "exo-0", "exo-1"):
        hosts = _hosts_toml_by_path(node)
        primary_base = "http://127.0.0.1:30434/v2" if node == "exo-prime" else "http://10.99.0.5:30434/v2"
        for registry, namespace, upstream in EXPECTED_MIRRORS:
            path = f"/etc/containerd/certs.d/{registry}/hosts.toml"
            assert path in hosts, f"{node}.bu missing {path}"
            config = tomllib.loads(hosts[path])
            assert config["server"] == upstream
            mirror = config["host"][f"{primary_base}/{namespace}"]
            assert mirror["capabilities"] == ["pull", "resolve"]
            assert mirror["override_path"] is True
            lan_mirror = config["host"][f"http://192.168.1.249:5000/v2/{namespace}"]
            assert lan_mirror["capabilities"] == ["pull", "resolve"]
            assert lan_mirror["override_path"] is True
        if node in ("exo-0", "exo-1"):
            local_config = tomllib.loads(hosts["/etc/containerd/certs.d/192.168.1.248:5000/hosts.toml"])
            assert local_config["host"]["http://10.99.0.5:30674"]["capabilities"] == ["pull", "resolve", "push"]
            assert local_config["host"]["http://192.168.1.248:5000"]["capabilities"] == ["pull", "resolve", "push"]
