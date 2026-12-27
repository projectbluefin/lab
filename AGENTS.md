# Lab — Agent Entry Point

Internal lab for feature development before sending PRs upstream: Argo
Workflows, Argo CD, KubeVirt, and manifests for the Gen-2 `exo-prime` +
`exo-0` + `exo-1` cluster (Bluefin Server + kubeadm + Cilium + USB4).

## Start here

1. Read this file.
2. Open the relevant skill or reference in the index below — the YAML under
   `clusters/exo-prime/` is the source of truth; docs index it and record
   non-obvious invariants.
3. Use [`Justfile`](Justfile) / [`docs/reference/agent-cheatsheet.md`](docs/reference/agent-cheatsheet.md)
   for commands and [`docs/ops/RUNBOOK.md`](docs/ops/RUNBOOK.md) for triage.

## What this repo is

Three purposes on `exo-prime` (control-plane) + `exo-0`<->`exo-1` (USB4 pair):

- **BuildStream build farm** — BuildGrid remote execution with Buildbarn
  CAS/AC/remote-asset, Dakota and Bluefin Server BST pipelines, Zot writable
  (`192.168.1.248:5000`) and pull-through cache (`192.168.1.249:5000`), QA,
  boot tests, and candidate promotion.
- **Local LLM inference** — llm-d (`llama.cpp` on Vulkan) serving Qwen4 35B-A3B
  as `ornith` on `exo-0` and `exo-1`.
- **Distributed ffmpeg encoding** — plain Workflows from video repos plus
  [`images/video-upscale/`](images/video-upscale/).

Internal only; KubeStellar Console is the sole private cluster-admin UI.

## Build / test / lint

```bash
just lint              # offline argo lint + semaphore topology test + dakota variants check
just check-python      # py_compile + advisory ruff
pytest tests/unit/     # unit tests
actionlint .github/workflows/*.yml .github/workflows/*.yaml
```

CI (`.github/workflows/lint.yaml`) also enforces the registry allowlist and
bans external floating `:latest` / `:latest-dev` tags.

## Boundaries

- Commit straight to `main`; no PR or merge-queue flow.
- Do not `kubectl apply` ArgoCD-owned resources under `clusters/exo-prime/`.
- Prefer CNCF/OCI tooling from [`fsdk-containers`](https://github.com/projectbluefin/fsdk-containers)
  over distro tooling. No RPM or `dnf` anywhere (runtime, Containerfile, or
  builder). Fetch upstream release artifacts by checksum. See
  [`docs/skills/gitops-argocd/image-policy.md`](docs/skills/gitops-argocd/image-policy.md).
- Never use distro-packaged `ffmpeg` (`ffmpeg-free` drops `libx265`/`libsvtav1`);
  use `ghcr.io/projectbluefin/bluefin`.
- Do not add Grafana or parallel cluster-admin dashboards alongside KubeStellar Console.
- Treat `exo-prime` as canonical; do not design automation for cloud or multi-cluster.
- Do not SSH into cluster nodes from a workstation; use `just`, `argo`, `kubectl`.
- Do not commit transient session artifacts, secrets, host-specific incidents, or failure logs.
- Issue tracker: `projectbluefin/lab`.

## Index

| Task | Doc |
|---|---|
| All docs index | [`docs/README.md`](docs/README.md) |
| Commands & quick triage | [`docs/reference/agent-cheatsheet.md`](docs/reference/agent-cheatsheet.md) |
| WorkflowTemplate & CronWorkflow index | [`docs/reference/workflow-reference.md`](docs/reference/workflow-reference.md) |
| Topology, endpoints & durable ops | [`docs/ops/RUNBOOK.md`](docs/ops/RUNBOOK.md) |
| Cluster bootstrap & Secrets | [`docs/ops/bootstrap.md`](docs/ops/bootstrap.md) |
| Argo Workflows traps | [`docs/skills/argo-workflows/SKILL.md`](docs/skills/argo-workflows/SKILL.md) |
| Argo CD & GitOps traps | [`docs/skills/gitops-argocd/SKILL.md`](docs/skills/gitops-argocd/SKILL.md) |
| Image policy & FSDK tool matrix | [`docs/skills/gitops-argocd/image-policy.md`](docs/skills/gitops-argocd/image-policy.md) |
| Cluster, Strix Halo, USB4 & Zot | [`docs/skills/cluster-tooling/SKILL.md`](docs/skills/cluster-tooling/SKILL.md) |
| BuildStream, BuildGrid & Buildbarn | [`docs/skills/cluster-tooling/buildstream.md`](docs/skills/cluster-tooling/buildstream.md) |
| KubeVirt & Dakota plain-root boot | [`docs/skills/kubevirt-vms/SKILL.md`](docs/skills/kubevirt-vms/SKILL.md) |
| Bluefin Server BST & dev keys | [`docs/skills/bluefin-server/SKILL.md`](docs/skills/bluefin-server/SKILL.md) |
| Dakota PR review loop | [`docs/skills/dakota-pr-review/SKILL.md`](docs/skills/dakota-pr-review/SKILL.md) |
| KubeStellar Console | [`docs/skills/console-dashboard/SKILL.md`](docs/skills/console-dashboard/SKILL.md) |
| Hive contributor on local llm-d | [`docs/skills/hive-contribute/SKILL.md`](docs/skills/hive-contribute/SKILL.md) |
| Human contributor workflow | [`CONTRIBUTING.md`](CONTRIBUTING.md) |
