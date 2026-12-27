# Lab

GitOps Bluefin Server + kubeadm + Cilium cluster on `exo-prime` + `exo-0` + `exo-1`, built on CNCF projects.

## Purpose

Internal lab for feature development before sending PRs upstream. Three purposes,
all built on the 40 Gbps point-to-point USB4 link between `exo-0` and `exo-1`
(`10.99.0.0/30`), with `exo-prime` as control-plane.
Clients on the LAN submit work as Argo Workflows.

| Purpose | What runs | USB4 role | Status |
|---|---|---|---|
| **BuildStream build farm** | BuildGrid remote execution (`buildgrid` ns) with Buildbarn CAS/action cache (`buildbarn` ns), plus the dakota OCI pipeline: `dakota-build-pipeline` / `bluefin-server-build-pipeline` execute on BuildGrid, publish to the Zot registry (`192.168.1.248:5000`), run Dakota QA and boot tests, and promote Zot candidates. Makes `projectbluefin/dakota`. | Hard admission gate: remote-execution actions and CAS transfers run pod-to-pod over the link; no Ethernet or local fallback. | Live |
| **Local LLM inference** | llama.cpp on Vulkan (`clusters/exo-prime/infra/llm-d.yaml`): `exo-0` and `exo-1` serve Qwen4 35B-A3B as `ornith` (OpenAI-compatible `/v1`). | Carries client and in-cluster traffic to the model servers. | Live |
| **Distributed ffmpeg encoding** | Plain Workflows from client tools (`tools/farm.py` in the video repos): frame-grid segments, parallel ffmpeg, `concat -c copy` join, ffprobe verify. | Chunk exchange between the compute nodes' pods. | Live per node; cross-node chunking over USB4 not built yet |

## Stack

| Layer | Project | Role |
|---|---|---|
| OS & Kubernetes | Bluefin Server + kubeadm + Cilium | Local 3-node cluster |
| VM workloads | [KubeVirt](https://kubevirt.io) | Ephemeral boot-test VMs (`bluefin-server-boot-test`) |
| CI/CD | [Argo Workflows](https://argoproj.github.io/argo-workflows/) | DAG pipeline orchestration |
| GitOps | [Argo CD](https://argo-cd.readthedocs.io) | Declarative cluster state from git |
| Control plane | [KubeStellar](https://kubestellar.io) | WDS/ITS control plane for the local lab |
| Administration | [KubeStellar Console](https://github.com/kubestellar/console) | Sole private cluster-admin and single-pane UI |

## Cluster Topology

| Host | Role | LAN IP |
|---|---|---|
| `exo-prime` | Control-plane | `192.168.1.104` |
| `exo-0` | Compute worker (USB4 mesh `exo-pair`) | `192.168.1.103` |
| `exo-1` | Compute worker (USB4 mesh `exo-pair`) | `192.168.1.102` |

| Namespace | Purpose |
|---|---|
| `argo` | Argo Workflows |
| `argocd` | ArgoCD controller |
| `buildgrid` | BuildGrid remote execution (controller, bots, CAS front, Postgres, workers) |
| `buildbarn` | Buildbarn CAS, action cache, and remote asset (storage only) |
| `llm-d` | Local LLM inference (llama.cpp on Vulkan) |
| `local-registry` | Zot writable registry (`192.168.1.248:5000`) + pull-through cache (`192.168.1.249:5000`) |

## GitOps Model

| Application | Syncs path | Namespace |
|---|---|---|
| `lab-workflows` | `clusters/exo-prime/workflow-templates/` | argo |
| `lab-infra` | `clusters/exo-prime/infra/` | argo (+ others) |

1. Edit `clusters/exo-prime/workflow-templates/` or `clusters/exo-prime/infra/` → push to `main` → ArgoCD reconciles.
2. **Never** `kubectl apply` or `argo create workflow-template` for tracked resources — ArgoCD overwrites them.

## Getting Started

See [docs/ops/bootstrap.md](/docs/ops/bootstrap.md) for full setup.

```bash
just setup-argocd                 # once
just argocd-sync
just run-bst-build                # dakota BST build on BuildGrid
just run-dakota-qa                # Dakota QA
just run-bluefin-server-build     # bluefin-server BST build
just run-zot-promotion ...        # promote a Zot candidate
just list-workflows
```

## Key Design Decisions

**No persistent VMs** — boot-test VMs are ephemeral and destroyed via `onExit`;
`just list-vms` shows zero VMs when no boot test is running.

**API-only operator model** — cluster reads and mutations go through the
`just` wrappers or `argo`/`kubectl`. No SSH to cluster nodes.

**One administration pane** — KubeStellar Console. No Grafana or parallel
dashboard framework.

**WorkflowTemplate over inline DAG** — reusable pipeline logic lives in
`clusters/exo-prime/workflow-templates/`; ArgoCD owns the template lifecycle.

## Documentation Map

| Doc | Purpose |
|---|---|
| [AGENTS.md](AGENTS.md) | Agent entry point |
| [docs/reference/workflow-reference.md](/docs/reference/workflow-reference.md) | WorkflowTemplate submit interface and reference |
| [docs/ops/bootstrap.md](/docs/ops/bootstrap.md) | Replicate this lab from scratch |
| [docs/ops/RUNBOOK.md](/docs/ops/RUNBOOK.md) | Architecture + failure modes |
| [docs/reference/agent-cheatsheet.md](/docs/reference/agent-cheatsheet.md) | Command reference |
| [docs/ops/lab-operations.md](/docs/ops/lab-operations.md) | Operator procedures |
