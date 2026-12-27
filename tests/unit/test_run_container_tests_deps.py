from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]
CONTAINER_RUNNER = ROOT / "clusters/exo-prime/workflow-templates/run-container-tests.yaml"


def _template(path, name):
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    return next(template for template in document["spec"]["templates"] if template["name"] == name)


def test_container_runner_preserves_nested_systemd_podman_requirement():
    runner = _template(CONTAINER_RUNNER, "run-container-tests")
    source = runner["script"]["source"]

    assert "command -v podman" in source
    assert "Podman is required for nested systemd QA" in source
    assert "--privileged" in source
    assert "--systemd=always" in source


def test_container_runner_uses_baked_runner_tools_without_dnf_bootstrap():
    runner = _template(CONTAINER_RUNNER, "run-container-tests")
    source = runner["script"]["source"]

    assert runner["script"]["image"] == "192.168.1.248:5000/dakota:testing"
    assert "dnf install -y" not in source
    assert "--cache-dir" in source
    assert "PIP_CACHE_DIR=/var/cache/bluefin-qa-pip" in source
    container_text = CONTAINER_RUNNER.read_text(encoding="utf-8")
    assert "lab.projectbluefin.io/role: compute" in container_text


def test_target_python_dependencies_remain_target_installs_with_load_bearing_pin():
    source = _template(CONTAINER_RUNNER, "run-container-tests")["script"]["source"]

    # These packages exercise the shipped target image, so they must still be
    # installed inside that disposable image rather than imported from the
    # runner's Python environment. python-uinput provides the `uinput` C
    # extension qecore.utility.check_uinput_availability() needs for synthetic
    # input events; the PyPI distribution name is `python-uinput`.
    assert 'qa_dependencies=("setuptools<81" qecore dogtail behave python-uinput)' in source
    assert "bluefin-qa-pip" in source
    assert "Sandbox._attach_version_status_to_report()" in source


def test_no_arc_runner_or_qa_wheels_in_exo_prime_manifests():
    offenders = []
    for path in sorted((ROOT / "clusters/exo-prime").rglob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        for needle in ("arc-runner", "/opt/qa-wheels"):
            if needle in text:
                offenders.append(f"{path.relative_to(ROOT)}: {needle}")
    assert not offenders, "Obsolete arc-runner/qa-wheels references found:\n" + "\n".join(offenders)

