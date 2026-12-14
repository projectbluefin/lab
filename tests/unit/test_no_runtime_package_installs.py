"""Workflow templates must not install packages at runtime (#660).

Runtime `dnf`/`apt` installs in Argo templates bypass the image allowlist
(the registry lint only inspects `image:` lines), make pipelines
unreproducible, and hard-down when a mirror is. Tools belong in a runner
image's Containerfile (build time), not in template scripts. pip installs
*inside the guest/DUT* (qecore/dogtail/behave provisioning) are out of
scope per #660: that is provisioning the device under test.
"""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "argo/workflow-templates"

RUNTIME_INSTALL = re.compile(r"\b(dnf|apt-get|apt)\s+install\b")


def _script_sources(path):
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    for template in doc["spec"]["templates"]:
        script = template.get("script") or {}
        if script.get("source"):
            yield template["name"], script["source"]
        for container in template.get("initContainers", []) or []:
            for arg in container.get("args", []) or []:
                yield template["name"], arg


def test_no_template_installs_packages_at_runtime():
    offenders = []
    for path in sorted(TEMPLATES.glob("*.yaml")):
        for name, source in _script_sources(path):
            if RUNTIME_INSTALL.search(source):
                offenders.append(f"{path.name}:{name}")
    assert offenders == [], offenders


def test_boot_test_uses_arc_runner_with_baked_tools():
    """bluefin-server-boot-test needs podman+zstd; both are baked into arc-runner."""
    doc = yaml.safe_load((TEMPLATES / "bluefin-server-boot-test.yaml").read_text(encoding="utf-8"))
    prepare = next(t for t in doc["spec"]["templates"] if t["name"] == "prepare-installer")
    assert prepare["script"]["image"].startswith("ghcr.io/projectbluefin/arc-runner")
    assert "dnf install" not in prepare["script"]["source"]

    containerfile = (ROOT / "images/arc-runner/Containerfile").read_text(encoding="utf-8")
    assert "podman" in containerfile
    assert "zstd" in containerfile
