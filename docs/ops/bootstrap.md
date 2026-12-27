# Bootstrap Guide (Gen-2 `exo-prime`)

Reproducing the 3-node Bluefin Server 26.09.2 + kubeadm + Cilium + USB4
cluster. Node configs under [`clusters/exo-prime/butane/`](../../clusters/exo-prime/butane/)
and Argo CD apps under [`clusters/exo-prime/apps/`](../../clusters/exo-prime/apps/)
are the source of truth.

## Hardware Prerequisites

- **Strix Halo compute nodes (`exo-0`, `exo-1`):** keep BIOS UMA carve-out at
  minimum **`512 MiB`** (raising it steals system RAM and shrinks GTT). Do
  **not** set `amd_iommu=off` (risks KubeVirt VFIO passthrough).
- **Storage:** dedicated 4 TB NVMe per node referenced by `/dev/disk/by-id/...`
  in each `.bu` file (mounted XFS at `/var/mnt/data`).

## Node Installation

Flash unattended installer USB sticks with
[`scripts/prepare-bluefin-usb-stick.sh`](../../scripts/prepare-bluefin-usb-stick.sh)
using the matching Butane config:

- `clusters/exo-prime/butane/exo-prime.bu` — control-plane; bootstraps
  Argo CD `homelab-root` pointing at `clusters/exo-prime/apps/`, sets
  `HOMELAB_KUBESTELLAR_FULL=no`, and configures MetalLB `192.168.1.246–.250`.
- `clusters/exo-prime/butane/exo-0.bu` — compute worker, dual-USB4 hub
  (`exo-prime` + `exo-1`), Strix Halo modprobe & NVMe tuning.
- `clusters/exo-prime/butane/exo-1.bu` — compute worker, USB4 leaf (`exo-0`).

`kubevirt` (v1.10.0, no CDI), `lab-infra`, and `lab-workflows` are reconciled
automatically by `homelab-root`.

## Out-of-Band Secrets (Never in Git)

| Namespace | Secret | Consumer |
|---|---|---|
| `local-registry` | `zot-auth` | `zot-local.yaml` (`htpasswd` for `zot-writer` & `zot-metrics`) |
| `argo` | `zot-writer-auth` | Build/promotion workflows pushing to `192.168.1.248:5000` |
| `argo` | `github-token` | Commit pollers, `github-status-reporter`, `dakota-pr-batch-pipeline` |
| `argo` | `bluefin-server-dev-boot-keys` | `bluefin-server-build-pipeline` (fixed dev keys) |
| `buildgrid` | `buildgrid-db-auth` | BuildGrid Postgres, controller, bots |
| `contribute` | `contribute` | `contribute-reviewed` StatefulSet (managed by `contribute-on`) |

## Backups

`exo-prime.bu` embeds [`scripts/backup-exo-prime-to-trunks.sh`](../../scripts/backup-exo-prime-to-trunks.sh)
on a 6-hour timer (`backup-exo-prime.timer`) to snapshot etcd over SSH and
retain the latest 14 archives.

## Verification

```bash
kubectl get nodes -o wide
kubectl get applications -n argocd
kubectl get workflowtemplate,cronworkflow -n argo
just list-vms
```
