"""Every templateRef/workflowTemplateRef in the repo must resolve (#963).

`dakota-build-publish-pipeline` (a cluster-side template with no file in
this repo) wired its publish step to `dakota-publish-pipeline/publish-all`,
which does not exist — any run getting past build failed at the handoff.
This guard makes that class of breakage fail in CI instead of on the
cluster: referenced WorkflowTemplate files must exist under
`argo/workflow-templates/` and must contain the referenced template.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_DIR = ROOT / "argo/workflow-templates"


def _template_names_by_file():
    names = {}
    for path in TEMPLATE_DIR.glob("*.yaml"):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        templates = doc.get("spec", {}).get("templates", []) or []
        names[doc["metadata"]["name"]] = {t["name"] for t in templates}
    return names


def _iter_refs(node):
    """Yield (kind, name, template-or-None) for every template reference."""
    if isinstance(node, dict):
        ref = node.get("templateRef")
        if isinstance(ref, dict) and ref.get("name"):
            yield "templateRef", ref["name"], ref.get("template")
        ref = node.get("workflowTemplateRef")
        if isinstance(ref, dict) and ref.get("name"):
            yield "workflowTemplateRef", ref["name"], None
        for value in node.values():
            yield from _iter_refs(value)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_refs(item)


def find_broken_refs(documents, known):
    """documents: iterable of (origin, parsed_doc). known: name -> template names."""
    broken = []
    for origin, doc in documents:
        if not isinstance(doc, dict):
            continue
        for kind, name, template in _iter_refs(doc):
            if name not in known:
                broken.append(f"{origin}: {kind} {name}/{template} — no such WorkflowTemplate file")
            elif template is not None and template not in known[name]:
                broken.append(f"{origin}: {kind} {name}/{template} — template not in {name}.yaml")
    return broken


def _repo_documents():
    docs = []
    for path in sorted([*TEMPLATE_DIR.glob("*.yaml"), *(ROOT / "manifests").glob("*.yaml")]):
        for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")):
            if isinstance(doc, dict):
                docs.append((path.relative_to(ROOT).as_posix(), doc))
    return docs


def test_all_in_repo_template_refs_resolve():
    broken = find_broken_refs(_repo_documents(), _template_names_by_file())
    assert broken == [], broken


def test_resolver_flags_the_963_phantom_publish_template():
    phantom = {
        "spec": {
            "templates": [
                {
                    "name": "main",
                    "dag": {
                        "tasks": [
                            {
                                "name": "publish-images",
                                "depends": "build-images.Succeeded",
                                "templateRef": {
                                    "name": "dakota-publish-pipeline",
                                    "template": "publish-all",
                                },
                            }
                        ]
                    },
                }
            ]
        }
    }
    broken = find_broken_refs([("dakota-build-publish-pipeline.yaml", phantom)], _template_names_by_file())
    assert broken == [
        "dakota-build-publish-pipeline.yaml: templateRef dakota-publish-pipeline/publish-all"
        " — no such WorkflowTemplate file"
    ]
