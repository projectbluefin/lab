"""Dakota QA suite catalog must only name suites that exist in testsuite (#1173).

projectbluefin/testsuite has no ``tests/system`` directory (verified against
its tree: smoke, common, developer, software, ...), so selecting ``system``
made behave die with ``ConfigError: No steps directory`` after provisioning
the whole nested target. The lab catalog now lists only real suites, and
the runner fails fast with a clear message if a configured suite directory
is missing instead of surfacing behave's ConfigError.
"""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

# Suites present as tests/<suite>/features in projectbluefin/testsuite.
KNOWN_SUITES = {"smoke", "common", "developer", "software"}


def _doc(relpath):
    return yaml.safe_load((ROOT / relpath).read_text(encoding="utf-8"))


def _dakota_qa():
    return _doc("argo/workflow-templates/dakota-qa-pipeline.yaml")


def _catalog_suites():
    doc = _dakota_qa()
    params = {p["name"]: p.get("value", "") for p in doc["spec"]["arguments"]["parameters"]}
    default_suites = {s for s in params["suites"].split(",") if s}
    pipeline = next(t for t in doc["spec"]["templates"] if t["name"] == "pipeline")
    items = set(pipeline["dag"]["tasks"][0]["withItems"])
    return default_suites, items


def test_dakota_catalog_names_only_real_testsuite_suites():
    default_suites, items = _catalog_suites()
    assert default_suites <= KNOWN_SUITES, default_suites - KNOWN_SUITES
    assert items <= KNOWN_SUITES, items - KNOWN_SUITES
    assert "system" not in default_suites
    assert "system" not in items


def test_nightly_dakota_selects_only_real_suites():
    doc = _doc("manifests/nightly-dakota.yaml")
    params = {
        p["name"]: p.get("value", "")
        for p in doc["spec"]["workflowSpec"]["arguments"]["parameters"]
    }
    suites = {s for s in params["suites"].split(",") if s}
    assert suites <= KNOWN_SUITES, suites - KNOWN_SUITES


def test_runner_allowlist_matches_catalog_and_fails_fast_on_missing_suite():
    doc = _doc("argo/workflow-templates/run-container-tests.yaml")
    runner = next(t for t in doc["spec"]["templates"] if t["name"] == "run-container-tests")
    source = runner["script"]["source"]
    match = re.search(r"case \"\$\{SUITE\}\" in\s+([^)]+)\)", source)
    assert match, "suite allowlist case not found in run-behave.sh"
    allowed = set(match.group(1).split("|"))
    _, items = _catalog_suites()
    assert items <= allowed
    assert "system" not in allowed
    # A configured suite whose features dir is absent must fail clearly,
    # before behave is invoked (behave would only say "No steps directory").
    assert 'tests/${SUITE}/features' in source
    assert "does not exist in testsuite" in source
    assert source.index("does not exist in testsuite") < source.index("python3 -m behave")
