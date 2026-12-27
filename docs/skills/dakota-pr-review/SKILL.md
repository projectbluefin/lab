---
name: dakota-pr-review
description: >
  Reviewing, building, QA-testing, repairing, and merging
  projectbluefin/dakota PRs using the exo-prime lab pipelines.
---

# Dakota PR Review Loop

Pipelines:
[`dakota-build-pipeline.yaml`](../../../clusters/exo-prime/workflow-templates/dakota-build-pipeline.yaml),
[`dakota-qa-pipeline.yaml`](../../../clusters/exo-prime/workflow-templates/dakota-qa-pipeline.yaml),
[`dakota-container-qa-pipeline.yaml`](../../../clusters/exo-prime/workflow-templates/dakota-container-qa-pipeline.yaml),
[`dakota-vm-boot-test.yaml`](../../../clusters/exo-prime/workflow-templates/dakota-vm-boot-test.yaml),
[`dakota-pr-batch-pipeline.yaml`](../../../clusters/exo-prime/workflow-templates/dakota-pr-batch-pipeline.yaml).
Images publish to `192.168.1.248:5000/dakota:<tag>`.

1. **Pin exact PR head SHA:** run `just run-bst-build <ref> https://github.com/projectbluefin/dakota.git <all|default> <commit-sha>`.
   Never add the upstream GHA `build` label to produce test images; the lab
   distributed RE build + QA is authoritative when upstream GHA is broken.
2. **Inspect child nodes, not just parent status:** `dakota-build-pipeline`
   marks non-blocking variants `continueOn`, so a `Succeeded` parent can hide
   failed variant builds.
3. **Separate infra blockers from PR defects:** BuildGrid/Buildbarn/USB4
   failures are lab blockers — repair the lab before judging the PR.
4. **Run QA against the built image:** `just run-dakota-qa` (container-only
   suites) and `just run-dakota-vm-boot image="192.168.1.248:5000/dakota:<tag>"`
   when runtime/kernel evidence is needed.
5. **Scoped repair loop:** fix localized element/build/test defects directly
   on the PR branch without force-pushing, then rebuild and re-test the new
   SHA. Stop for design, security, or cross-repo changes.
6. **Merge gate:** require a fresh green RE build + QA on the current head SHA.
   Never treat `automerge` or `chore/deps` labels as maintainer approval.
