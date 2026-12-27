# Lab Documentation Index

The YAML under `clusters/exo-prime/`, `images/`, `scripts/`, and `Justfile`
is the source of truth. These docs index the repo and record non-obvious
operational invariants.

- **Entry point & policy** → [`AGENTS.md`](../AGENTS.md)
- **Contributing** → [`CONTRIBUTING.md`](../CONTRIBUTING.md)
- **Security posture** → [`SECURITY.md`](../SECURITY.md)

## Operations & Reference

- [`ops/RUNBOOK.md`](ops/RUNBOOK.md) — topology, endpoints, code map & durable ops
- [`ops/bootstrap.md`](ops/bootstrap.md) — Gen-2 node bootstrap, Secrets & backups
- [`reference/agent-cheatsheet.md`](reference/agent-cheatsheet.md) — command selector & quick triage
- [`reference/workflow-reference.md`](reference/workflow-reference.md) — WorkflowTemplate & CronWorkflow index

## Skills (Non-Obvious Invariants)

- [`skills/argo-workflows/SKILL.md`](skills/argo-workflows/SKILL.md) — Argo, `templateRef`, bootc & nested GNOME/Wayland QA traps
- [`skills/bluefin-server/SKILL.md`](skills/bluefin-server/SKILL.md) — Bluefin Server BST dev-key loop & release verification
- [`skills/cluster-tooling/SKILL.md`](skills/cluster-tooling/SKILL.md) — Gen-2 platform, Strix Halo, USB4 & Zot v2.1.24 traps
- [`skills/cluster-tooling/buildstream.md`](skills/cluster-tooling/buildstream.md) — BuildGrid, Buildbarn & `bb-storage` RE invariants
- [`skills/console-dashboard/SKILL.md`](skills/console-dashboard/SKILL.md) — KubeStellar Console auth, boundaries & quirks
- [`skills/dakota-pr-review/SKILL.md`](skills/dakota-pr-review/SKILL.md) — Dakota PR review & repair loop
- [`skills/gitops-argocd/SKILL.md`](skills/gitops-argocd/SKILL.md) — Argo CD SSA, sync & reconciliation traps
- [`skills/gitops-argocd/image-policy.md`](skills/gitops-argocd/image-policy.md) — CNCF/OCI policy, Zot cache upstreams & FSDK tool matrix
- [`skills/hive-contribute/SKILL.md`](skills/hive-contribute/SKILL.md) — Hive contributor on local `llm-d` Qwen4 (`ornith`)
- [`skills/kubevirt-vms/SKILL.md`](skills/kubevirt-vms/SKILL.md) — KubeVirt & Dakota plain-root QEMU/KVM boot lane
