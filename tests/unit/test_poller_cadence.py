from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]
CRON_PATH = ROOT / "clusters/exo-prime/infra/cron-workflows.yaml"


def load_cron(name: str) -> dict:
    for doc in yaml.safe_load_all(CRON_PATH.read_text(encoding="utf-8")):
        if doc and doc.get("metadata", {}).get("name") == name:
            return doc
    raise AssertionError(f"CronWorkflow {name!r} not found in {CRON_PATH}")


def workflow_parameters(spec: dict) -> dict:
    return {
        parameter["name"]: parameter.get("value")
        for parameter in spec["workflowSpec"]["arguments"]["parameters"]
    }


def test_dakota_image_poller_removed():
    names = {
        doc.get("metadata", {}).get("name")
        for doc in yaml.safe_load_all(CRON_PATH.read_text(encoding="utf-8"))
        if doc
    }
    assert "image-poll-dakota" not in names


def test_nightly_dakota_remains_the_daily_qa_path():
    spec = load_cron("nightly-dakota")["spec"]

    assert spec["suspend"] is False
    assert spec["schedules"] == ["0 3 * * *"]
    assert workflow_parameters(spec)["variant"] == "dakota"
