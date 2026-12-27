# Lab

GitOps Bluefin Server + kubeadm + Cilium cluster on `exo-prime`, `exo-0`, and
`exo-1`, built on CNCF tooling. See [`AGENTS.md`](AGENTS.md) for policy and
[`docs/README.md`](docs/README.md) for the documentation index.

## Purpose

| Purpose | Stack | USB4 role |
|---|---|---|
| **BuildStream build farm** | BuildGrid RE (`buildgrid`) + Buildbarn CAS/AC/remote-asset (`buildbarn`) + Zot (`192.168.1.248:5000`, cache `192.168.1.249:5000`) | Hard admission gate over `exo-0`<->`exo-1` (`10.99.0.0/30`) |
| **Local LLM inference** | `llm-d` (`llama.cpp` Vulkan, Qwen4 35B-A3B as `ornith`) on `exo-0` and `exo-1` | East-west traffic to model servers |
| **Distributed ffmpeg encoding** | Plain Workflows from video repos + [`images/video-upscale/`](images/video-upscale/) | Chunk exchange between compute nodes |

## Stack

| Layer | Project | Role |
|---|---|---|
| OS & Kubernetes | Bluefin Server 26.09.2 + kubeadm + Cilium | 3-node cluster |
| Ingress / LB | Envoy Gateway + MetalLB (`192.168.1.246–.250`) | Gateway `*.home.arpa` + registry VIPs |
| VM workloads | [KubeVirt](https://kubevirt.io) `v1.8.2` | Ephemeral boot-test VMs |
| CI/CD | [Argo Workflows](https://argoproj.github.io/argo-workflows/) | Pipeline orchestration |
| GitOps | [Argo CD](https://argo-cd.readthedocs.io) | Reconciles `clusters/exo-prime/` |
| Administration | [KubeStellar Console](https://github.com/kubestellar/console) | Sole private cluster-admin UI (`https://kubestellar.home.arpa`) |

## Topology

| Node | Role | LAN IP | USB4 |
|---|---|---|---|
| `exo-prime` | Control-plane | `192.168.1.104` | `10.99.0.5/30` ↔ `exo-0` |
| `exo-0` | Compute (`exo-pair`, `strix-halo`) | `192.168.1.103` | `10.99.0.1/30` ↔ `exo-1`, `10.99.0.6/30` ↔ `exo-prime` |
| `exo-1` | Compute (`exo-pair`, `strix-halo`) | `192.168.1.102` | `10.99.0.2/30` ↔ `exo-0` |

## GitOps Apps

`homelab-root` (bootstrapped by `exo-prime.bu`) reconciles `clusters/exo-prime/apps/`:

| App | Wave | Source | Namespace |
|---|---|---|---|
| `kubevirt` | 1 | `kubevirt/kubevirt` `v1.8.2` | `kubevirt` |
| `node-feature-discovery` | 3 | `node-feature-discovery` `0.19.0` | `node-feature-discovery` |
| `lab-infra` | 5 | `clusters/exo-prime/infra/` | `kube-system` (+ resource ns) |
| `lab-workflows` | 6 | `clusters/exo-prime/workflow-templates/` | `argo` |

Never `kubectl apply` resources owned by these Applications.

## Quickstart

See [`Justfile`](Justfile) and [`docs/ops/bootstrap.md`](docs/ops/bootstrap.md):

```bash
just argocd-status
just run-bst-build
just run-dakota-qa
just run-bluefin-server-build
just list-workflows
```

## Documentation Map

- [`AGENTS.md`](AGENTS.md) — entry point & boundaries
- [`docs/README.md`](docs/README.md) — full doc index
- [`docs/ops/RUNBOOK.md`](docs/ops/RUNBOOK.md) — topology, endpoints & durable ops
- [`docs/ops/bootstrap.md`](docs/ops/bootstrap.md) — node bootstrap & Secrets
- [`docs/reference/agent-cheatsheet.md`](docs/reference/agent-cheatsheet.md) — command selector & quick triage
- [`docs/reference/workflow-reference.md`](docs/reference/workflow-reference.md) — WorkflowTemplates & CronWorkflows
