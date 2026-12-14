"""Static contract for run-chairlift-bazzite-tests (ChairLift's Bazzite regression lane)."""

import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "argo/workflow-templates/run-chairlift-bazzite-tests.yaml"


def _doc():
    return yaml.safe_load(TEMPLATE.read_text(encoding="utf-8"))


def _template(name):
    return next(t for t in _doc()["spec"]["templates"] if t["name"] == name)


def test_parameters_cover_both_bazzite_images():
    names = [p["name"] for p in _doc()["spec"]["arguments"]["parameters"]]
    assert names == [
        "chairlift-repo",
        "chairlift-branch",
        "bazzite-kde-image",
        "bazzite-gnome-image",
    ]
    defaults = {p["name"]: p["value"] for p in _doc()["spec"]["arguments"]["parameters"]}
    assert defaults["bazzite-kde-image"] == "ghcr.io/ublue-os/bazzite:stable"
    assert defaults["bazzite-gnome-image"] == "ghcr.io/ublue-os/bazzite-gnome:stable"


def test_dag_runs_kde_and_gnome_in_parallel():
    dag = _template("run-chairlift-bazzite-tests")["dag"]["tasks"]
    assert [t["name"] for t in dag] == ["bazzite-kde", "bazzite-gnome"]


def test_init_container_builds_chairlift_and_probe():
    init = _template("test-bazzite")["initContainers"][0]
    assert init["image"].startswith("golang:1.27")
    script = init["args"][0]
    assert "CGO_ENABLED=0 make build" in script
    assert "imageinfo.VariantBazzite" in script
    # DefaultFoundationID takes imageinfo.Info (not bool) and returns the
    # Bazzite mark for Bazzite images (chairlift internal/livery).
    assert "livery.DefaultFoundationID(info)" in script
    assert "livery.DefaultFoundationID(info.IsGaming())" not in script
    assert "livery.BazziteDefaultID" in script
    assert "pageview.ShowGamingGroup" in script
    assert "pageview.ShowChannelGroup" in script
    assert "homebrew.ExecutablePath()" in script
    result = subprocess.run(["bash", "-n"], input=script, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


def test_main_container_unpacks_brew_and_runs_probe():
    main = _template("test-bazzite")["container"]
    script = main["args"][0]
    assert "/usr/share/homebrew.tar.zst" in script
    assert "/workspace/bazzite-probe" in script
    assert not re.search(r"export PATH=.*linuxbrew", script), "probe must verify brew fallback without PATH"
    result = subprocess.run(["bash", "-n"], input=script, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
